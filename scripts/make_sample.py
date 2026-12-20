"""Regenerate the demo data embedded in frontend/index.html from the test scenario."""
import json, pathlib, re, sys
root = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "src"), str(root / "tests")]
from scoring import evaluate
from sample_data import scenario

now, grounds, stations = scenario()
data = json.dumps(evaluate(grounds, stations, now=now), separators=(",", ":")).replace("</", "<\\/")
page = root / "frontend" / "index.html"
html = page.read_text()
html = re.sub(r'(<script id="sample" type="application/json">).*?(</script>)',
              lambda m: m.group(1) + data + m.group(2), html, flags=re.S)
page.write_text(html)
print("embedded", len(data), "bytes")
