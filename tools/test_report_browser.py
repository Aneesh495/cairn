"""Verify the actual synthetic native demo report in desktop/mobile Chrome."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread

PROBE = """<script>
(() => {
  const p=document.createElement("p");p.id="native-report-test";
  try {
const rows=()=>Array.from(document.querySelectorAll(".file-row"));
const visible=()=>rows().filter(r=>!r.hidden);
const search=document.getElementById("search"), state=document.getElementById("state");
const total=rows().length;
const status=document.getElementById("file-filter-status");
const resetButton=document.getElementById("reset-filters");
const countText=()=>status.textContent;
const initialCount=countText()==="4 of 4 displayed paths." && resetButton.disabled;
const summary=document.querySelector("main").innerText;
const frontier=summary.includes("Exact minimum additional losses: 1") && summary.includes("4 observed minimal damaging sets");
search.value="run-a.bin"; search.dispatchEvent(new Event("input"));
const path=visible().length===1 && visible()[0].cells[0].textContent.includes("run-a.bin") && countText()==="1 of 4 displayed paths." && !resetButton.disabled;
search.value="";search.dispatchEvent(new Event("input"));
state.value="lost";state.dispatchEvent(new Event("change"));
const noLost=visible().length===0 && countText()==="0 of 4 displayed paths. No matching paths.";
state.value="all";state.dispatchEvent(new Event("change"));
const reset=visible().length===total&&total===4 && countText()==="4 of 4 displayed paths.";
search.value="does-not-exist"; search.dispatchEvent(new Event("input"));
state.value="lost"; state.dispatchEvent(new Event("change"));
const empty=visible().length===0 && countText().includes("No matching paths.");
resetButton.click();
const clickReset=visible().length===total && search.value==="" && state.value==="all" && resetButton.disabled && document.activeElement===search;
const layout=document.documentElement.scrollWidth<=window.innerWidth;
p.textContent=frontier&&path&&noLost&&reset&&layout&&initialCount&&empty&&clickReset?"PASS":"FAIL "+[frontier,path,noLost,reset,layout,initialCount,empty,clickReset].join(",");
  } catch (error) {
    p.textContent="FAIL browser exception: "+String(error);
  }
  document.body.prepend(p);
})();
</script>"""


def main(report, chrome):
    with TemporaryDirectory(prefix="cairn-browser-") as d:
        root=Path(d)
        html=report.read_text()
        if html.count("</body>")!=1:
            raise RuntimeError("Unexpected report structure")
        (root/"index.html").write_text(html.replace("</body>",PROBE+"</body>"))
        handler=partial(SimpleHTTPRequestHandler,directory=root)
        with ThreadingHTTPServer(("127.0.0.1",0),handler) as server:
            worker=Thread(target=server.serve_forever,daemon=True)
            worker.start()
            try:
                for size in ("1280,800","390,844"):
                    dom=subprocess.check_output([chrome,"--headless","--no-sandbox","--disable-gpu","--no-first-run",
                         "--disable-background-networking",f"--window-size={size}",f"--user-data-dir={root/size}",
                         "--dump-dom",f"http://127.0.0.1:{server.server_port}/"],text=True,stderr=subprocess.DEVNULL,timeout=30)
                    if '<p id="native-report-test">PASS</p>' not in dom:
                        raise RuntimeError(next((line for line in dom.splitlines() if '<p id="native-report-test">' in line),"Missing native browser result"))
            finally:
                server.shutdown()
                worker.join()
    print("Native report browser PASS: exact loss witness, path/state filter, status, empty and reset, desktop/mobile")


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])
