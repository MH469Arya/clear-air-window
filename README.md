# Clear Air Window

**Pick when and where your campus cricket team should practise during winter smog, with an honest error bar on every number.**

🔗 **Live demo:** https://clear-air-window-vzvooz.amplify.app
🎥 **Demo video:** https://youtu.be/70rt268fi7c

![Clear Air Window running live on AWS](docs/screenshot-live.png)

## The problem

Winter smog is worst in the early morning, which is exactly when campus teams train. A captain has to choose a **ground** and a **time** using air-quality readings that don't agree:

- **Main Ground** has a monitor 0.1 km away that reported 8 minutes ago.
- **East Turf** only has a station 10 km away that last reported 4 hours ago.

Treating both numbers as equally true is wrong. Ignoring the second is wasteful. Clear Air Window compares them fairly and shows its working.

## How it handles a far, old reading

Every reading becomes an **estimate with an error bar** (`src/scoring.py`):

1. **Shift to the right hour.** A stale reading is scaled to the practice hour using the station's daily smog curve, which is learned nightly from 14 days of its own history. A 6 a.m. inversion reading isn't mistaken for afternoon air.
2. **Widen the error bar.** Relative error = 10% base + 3% per km + 6% per hour since the last report + 3% per hour of forecast lead (capped at 45%).
3. **Weigh, don't average.** Stations within 25 km are merged by inverse-variance weighting, so a fresh monitor next door dominates and a far, stale one only nudges. Readings older than 12 hours are dropped.
4. **Decide cautiously.** Options are ranked by **estimate + 1σ**. If a riskier option has a lower central estimate, the app says so and the captain decides.

For every ground, the page shows which stations it used, how far away each one is, **when each last reported**, and how much each counts.

## Architecture

![Architecture](docs/architecture.png)

| AWS service | Role |
|---|---|
| **AWS Lambda** (Python 3.12, arm64) | `ingest` collects readings, `learn_profile` learns each station's daily smog curve, `recommend` scores every ground × slot option |
| **Amazon EventBridge Scheduler** | Runs `ingest` every 15 minutes and `learn_profile` nightly at 02:30 IST |
| **Amazon DynamoDB** | Single-table design: grounds, stations (latest reading + learned curve), reading history with a 15-day TTL |
| **Lambda function URL** | Public HTTPS API for the page, with CORS limited to the site's origin |
| **AWS Amplify Hosting** | Serves the front-end over HTTPS (deployed from a .zip, no build step) |
| **AWS CloudFormation + IAM** | Created by SAM; each function gets its own least-privilege role |

**AWS open source tools:** AWS SAM and the SAM CLI (infrastructure as code: one `template.yaml` builds and deploys everything), the AWS CLI v2 (`aws login`, invoking functions, testing the API) and boto3/botocore (the Python SDK used in every Lambda).

### DynamoDB layout

| PK | SK | Holds |
|---|---|---|
| `GROUND` | ground id | name, lat, lon |
| `STATION` | station id | name, lat, lon, latest value + time, learned profile |
| `READ#<station>` | ISO time | value, ttl |

`recommend` needs only two Query calls, however much history piles up.

## Data

The deployed version uses a **mock provider**: two sample stations whose values follow a realistic winter smog curve, one reporting every 15 minutes and one 4 hours stale. Switching to live readings from the [OpenAQ](https://openaq.org) v3 API is one redeploy with `Provider=openaq` and an API key.

## Run it yourself

Prerequisites: AWS CLI v2 (signed in with `aws login`), AWS SAM CLI and Python 3.12+ with `pip install boto3 "botocore[crt]"`.

```bash
# Backend
sam build
sam deploy --guided          # Provider=mock, OpenAQApiKey=none
python scripts/seed_grounds.py <TableName> main "Main Ground" 19.2352 72.9818
python scripts/seed_grounds.py <TableName> east "East Turf" 19.1700 73.1250
aws lambda invoke --function-name <IngestFunction> out.json
curl <ApiUrl>

# Front-end on AWS Amplify Hosting
#   set apiUrl in frontend/config.js, then zip the two files:
tar -a -c -f site.zip -C frontend index.html config.js
#   Amplify console > Create app > Continue with .zip upload > site.zip (no build)
#   then allow only that site to call the API:
sam deploy --parameter-overrides Provider=mock OpenAQApiKey=none AllowedOrigin=https://<your-app>.amplify.app
```

If the function URL returns `403 Forbidden`, add the `lambda:InvokeFunction` permission:
`aws lambda add-permission --function-name <RecommendFunction> --statement-id UrlInvoke --action lambda:InvokeFunction --principal "*" --invoked-via-function-url`

## Tests

```bash
python -m pytest tests            # scoring logic, no AWS needed
python scripts/make_sample.py     # re-embed demo data in frontend/index.html
```

## Project structure

```
template.yaml          AWS SAM: DynamoDB, 3 Lambdas, 2 schedules, function URL
src/scoring.py         estimate + error bar, inverse-variance merge, ranking
src/ingest.py          scheduled data collection (mock or OpenAQ)
src/learn_profile.py   nightly daily-smog-curve learning
src/recommend.py       API handler
src/store.py           DynamoDB access
frontend/              static page for Amplify Hosting (index.html, config.js)
scripts/               seed grounds, regenerate demo data
tests/                 pytest suite
```

## Roadmap

- Live OpenAQ / CPCB readings and real campus ground coordinates
- Calibrate the error constants against how each estimate compared with the next real reading

## Notes

The bands follow India's CPCB PM2.5 breakpoints, which are defined for 24-hour averages; here they're a practical guide for a 1–3 hour session. This isn't medical advice.

## License

MIT
