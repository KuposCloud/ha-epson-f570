"""Pack a finished printer job for the plugin: python pack_job.py job.prn sheet|roll
Replaces the user and computer name the Epson driver writes in the job header, keeping its length."""
import gzip, pathlib, re, sys
data = pathlib.Path(sys.argv[1]).read_bytes()
head = data[:400]
m = re.search(rb"\r\x0c(.)", head, re.S)            # field 0c = user name, field 0d = computer name
assert m, "no user name field found"
u = m.end(); n = m[1][0]
assert head[u+n:u+n+1] == b"\r", "no computer name field found"
c = u+n+2; k = head[u+n+1]
new = head[:u] + b"Owner".ljust(n)[:n] + head[u+n:c] + (b"\\\\HOMEASSISTANT".ljust(k))[:k] + head[c+k:]
print("user field", n, "bytes, computer field", k, "bytes")
out = new + data[400:]
assert len(out) == len(data)
print("bytes changed:", sum(a != b for a, b in zip(head, new)), "all in the header")
dst = pathlib.Path(__file__).parents[1] / "custom_components/epson_f570/jobs" / f"{sys.argv[2]}.prn.gz"
dst.write_bytes(gzip.compress(out, 9, mtime=0)); print(dst.name, dst.stat().st_size)
