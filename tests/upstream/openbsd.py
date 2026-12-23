"""Run OpenBSD regress/usr.bin/sed Makefile targets without BSD make."""

import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import signal
import subprocess
import sys
import tempfile


ROOT = "https://raw.githubusercontent.com/openbsd/src/ced57b23db3631e4a3c0b6d70fd4135b1296b69a/"
SHA256 = {
    "commandD1.expected": "13b88a751ce260d1a650b532d76b7e1b89f6525f437a7c31c59ed18aea0af7b6",
    "commandD1.sed": "22ee8e26a167df9f169852d53cbba85f85d3448ed8e64c38a7eb6316fba53b05",
    "commandD2.expected": "cca126f1df95276e9e182fbd6710e8444beca0fbb433b55c2e1780205155e66b",
    "commandD2.sed": "19afcf7e834dc3403bc1ce7e1e86ef9fea77d856b8aa6ef5b3f9e2a6f86d2072",
    "commandc1.expected": "b9e68e1bea3e5b19ca6b2f98b73a54b73daafaa250484902e09982e07a12e733",
    "commandc1.sed": "0d0e85e9eaa654cedb3b4af4e1af340048b46f40ec9f75a3ad09a8930f4bd8e2",
    "commandl1.expected": "a222ef03f093f10b20332d278ce34a750da2fab2a51af93c24ac5df038e02dad",
    "commandl1.sed": "45caa5f51c87a14a255c9d8be16dbadebcc354c66d78d2c974d5302d96f7efaf",
    "commandl2.expected": "b9e68e1bea3e5b19ca6b2f98b73a54b73daafaa250484902e09982e07a12e733",
    "commandl2.sed": "d0402b5cb4d5d7a8a0b97f9db1afaef09c64d0616132962bd4108cd31def509f",
    "hanoi.expected": "5d9e5e86d9dcd23e04f8559b0f04c0901898d665b3368053d4c205c852e8b637",
    "hanoi.in": "99296466ec44782db42f18c4e9689cf9aeb571b44bdbfe839120595ac37e7e81",
    "hanoi.sed": "8d392025605dbcdbf1ea8e021a48d96d205ce4d7fe91a3f0b87554422d820ca0",
    "inplace.in": "af274a1d1e2b5b4e105c55a4c9fb575b0b58153e385c2bd4e969376aedc8a790",
    "inplace2.expected": "94ba4d58995bbce6c457cea43e43d39e5efc234201e40b6094c49eecde377308",
    "inplace2.in": "15da68e3e98f8643b80f4f5481c7e6010fa01ccb02ac88097cd16bad0d9005bd",
    "inplace3.expected": "66cf6706bd2c3d418ed7f30033b19847939830edc1f0ab48cdef7c30fef7114c",
    "inplace3.in": "f262d20c7de2dc6d7faad5586c043e17a009d250c9a266b0428c3bdd196d0cbf",
    "math.expected": "3d332ddee424fa349d6376e9bdccfe03f80c6b933d87c543ed83a3f53d6e9a8f",
    "math.in": "9b834b3313c5ba9112af1102d5f769d0cc52de8737d26fef849ff6d10bb652c2",
    "math.sed": "f541135d15ce96368ac6ad03019a0bca98c249ec39cec351dbd2ff9819a2418b",
    "negation.expected": "b5bb9d8014a0f9b1d61e21e796d78dccdf1352f23cd32812f4850b878ae4944c",
    "sedtest.expected": "f25f2b1dfd00179122b7d0d1c889ed9356b1f134313b28c2cd1a14dee9e41a99",
    "sedtest.sh": "4e8d0ca660c82df5cb76ee20ecb514eec324850287f6bb35ac1e9da8a6513acf",
    "sierpinski.expected": "68596d9999dcd02a86480683d3c97bb732c805c0a856c0e8a2657a878ce616c3",
    "sierpinski.in": "af274a1d1e2b5b4e105c55a4c9fb575b0b58153e385c2bd4e969376aedc8a790",
    "sierpinski.sed": "576583d84ec27b516c5e45667f238f46fde3bf1c49adf9498d3cd65d45e377b3",
    "substitute.sh": "143c793aa7cdcf95fde1f4ef8872b0580b6d01bb146b5da78ec6228cf292881e",
    "web2": "ceadfd1345c5393710808887292ea009e19a24a826c9cccfa91753a522ad88ca",
}


def fetch(cache, name):
    path = cache / name
    data = path.read_bytes() if path.exists() else b""
    if hashlib.sha256(data).hexdigest() != SHA256[name]:
        directory = "share/dict/" if name == "web2" else "regress/usr.bin/sed/"
        data = subprocess.check_output([
            "curl", "-fsSL", "--retry", "2", "--max-time", "30", ROOT + directory + name
        ], timeout=110)
        if hashlib.sha256(data).hexdigest() != SHA256[name]:
            raise ValueError(f"OpenBSD checksum mismatch: {name}")
        path.write_bytes(data)
    return data


def run(work, args, data=b"", timeout=10):
    with subprocess.Popen(args, cwd=work, env={"PATH": "/bin:/usr/bin", "LC_ALL": "C"},
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          start_new_session=True) as process:
        try:
            out, err = process.communicate(data, timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            raise
        return process.returncode, out, err


def sedtest(work, files):
    # Replace all bare sed helpers (rulers, dictionary, input generation).
    # Number the 200 w files in C sort order so A and a stay distinct on APFS.
    words = files["web2"].decode("ascii").splitlines()[:200]
    ranks = {word: i for i, word in enumerate(sorted(words))}
    (work / "writes").write_text("".join(
        f"s/^/{word}/w tmpdir/{ranks[word]:03d}\n" for word in words))
    (work / "bytes").write_bytes(bytes(range(1, 256)) + b"\n\n")
    script = files["sedtest.sh"].decode()
    script = script.replace('echo "Test $1:$MARK" | sed \'s/./=/g\'',
                            'title="Test $1:$MARK"; printf "%*s\\n" "${#title}" "" | tr " " "="')
    script = re.sub(r"\tsed '200q'.*", "\tcp writes script1", script)
    script = script.replace(r"sed 's/_/\//' lines1", "tr _ / <lines1")
    script = re.sub(r"\t\{ jot .*", "\tcp bytes lines3", script)
    script = script.replace(r'echo "A\nB"', r'printf "A\nB\n"')
    # Keep testing after any unexpectedly accepted invalid argument.
    for line in script.splitlines():
        if line.endswith(" && exit 1"):
            cmd = line.split(" &&")[0]
            notice = shlex.quote("accepted invalid command: " + cmd.strip())
            script = script.replace(line, f"{cmd} && echo {notice} >&4")
    # No possible PATH fallback to the platform sed.
    script = 'sed() { ./sed "$@"; }\n' + script
    (work / "tests.sh").write_text(script)
    rc, notices, err = run(work, ["/bin/sh", "tests.sh", "./sed", "log"], timeout=45)
    expected = files["sedtest.expected"]
    actual = (work / "log").read_bytes()
    if not rc and not notices and actual == expected:
        return "pass", "102 marked cases + error checks"

    def sections(log):
        parts = re.split(rb"(?m)^=+\nTest ([\d.]+):\d+\n=+\n", log)
        return dict(zip(parts[1::2], parts[2::2]))

    want, got = sections(expected), sections(actual)
    bad = [key.decode() for key in want if want[key] != got.get(key)]
    detail = f"{len(bad)}/{len(want)} marked cases differ: " + ", ".join(bad)
    if rc:
        detail += f"; exit {rc}: " + err[:500].decode(errors="replace")
    if notices:
        detail += "; " + notices.decode(errors="replace").strip().replace("\n", "; ")
    return "fail", detail


def substitute(work, files):
    # Upstream prints mismatches but never increments err. Replay its t/tf
    # table directly, checking raw output and exit status without hexdump.
    failures = []
    count = 0
    for line in files["substitute.sh"].decode().splitlines():
        if not line.startswith("t "):
            continue
        _, text, expr, glob, *indexed = shlex.split(line)
        for i, replacement in enumerate([glob, *indexed, text]):
            pattern = f"s/{expr}/x/{i or 'g'}"
            for end in (b"\n", b""):
                count += 1
                data = text.encode() + end
                want = replacement.encode() + end if data else b""
                rc, out, _ = run(work, ["./sed", "-E", pattern], data)
                if rc or out != want:
                    failures.append(f"{pattern} on {data!r}: expected {want!r}, got {out!r} (exit {rc})")
    if failures:
        return "fail", f"{len(failures)}/{count} failed: " + "; ".join(failures[:4])
    return "pass", f"{count} checks"


COMMANDS = {
    "commandl1": b"a\nbb\n", "commandl2": b"abc", "commandc1": b"abc",
    "commandD1": b"a\nbb\n", "commandD2": b"a\nbb\n\n",
}
INPLACE = {
    "inplace": ["-f", "sierpinski.sed"],
    "inplace2": ["s/PROG/GROP/g"],
    "inplace3": ["s/#PermitRootLogin no/PermitRootLogin yes/g"],
}


def target(work, files, name):
    if name == "sedtest":
        return sedtest(work, files)
    if name == "substitute":
        return substitute(work, files)
    expected = "sierpinski" if name == "inplace" else name
    want = files[expected + ".expected"]
    data = b""
    if name == "negation":
        args, data = ["1!!s/foo/bar/"], b"foo\n"
    elif name in INPLACE:
        dest = work / (name + ".txt")
        dest.write_bytes(files[name + ".in"])
        args = ["-i", *INPLACE[name], dest.name]
    elif name in COMMANDS:
        args, data = ["-f", name + ".sed"], COMMANDS[name]
    else:
        args = ["-nf" if name == "sierpinski" else "-f", name + ".sed", name + ".in"]
    for arg in args:
        if arg in files:
            (work / arg).write_bytes(files[arg])
    rc, out, err = run(work, ["./sed", *args], data)
    if rc:
        return "fail", f"exit {rc}: " + err[:300].decode(errors="replace")
    if name in INPLACE:
        if not dest.exists():
            return "fail", "in-place file missing"
        out = dest.read_bytes()
    if out != want:
        return "fail", f"expected {len(want)} bytes {want[:60]!r}, got {len(out)} {out[:60]!r}"
    return "pass", ""


def main(binary, cache_root, report_root, reference):
    cache = Path(cache_root) / "openbsd"
    reports = Path(report_root) / "openbsd"
    for folder in (cache, reports):
        folder.mkdir(parents=True, exist_ok=True)
    files = {name: fetch(cache, name) for name in SHA256}
    results = []
    for name in ("sedtest", "substitute", "hanoi", "math", "sierpinski", "negation",
                 *INPLACE, *COMMANDS):
        with tempfile.TemporaryDirectory(dir=reports) as tmp:
            work = Path(tmp)
            (work / "sed").symlink_to(binary)
            try:
                status, detail = target(work, files, name)
            except subprocess.TimeoutExpired as exc:
                status, detail = "timeout", str(exc)
            results.append(dict(suite="openbsd", name=name, status=status, detail=detail))
    (reports.parent / "openbsd.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
