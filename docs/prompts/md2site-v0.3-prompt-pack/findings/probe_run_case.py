# REFERENCE ONLY: seed script from the pre-pack probe of md2site 0.2.0 (paths are /tmp/stress/*). Port into tests/stress/ (Prompt 20).
import sys, time, json, resource, io, contextlib, traceback
from md2site.cli import main
d = sys.argv[1]
t = time.perf_counter(); exc = None; rc = None
err = io.StringIO()
try:
    with contextlib.redirect_stderr(err):
        rc = main(["build", d, "--out", d + "/../out_" + d.split("/")[-1], "--quiet"])
except BaseException as e:
    exc = f"{type(e).__name__}: {str(e)[:120]}"
print(json.dumps({"rc": rc, "secs": round(time.perf_counter()-t, 2),
                  "rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024),
                  "exc": exc, "stderr_tail": err.getvalue()[-150:].replace("\n"," | ")}))
