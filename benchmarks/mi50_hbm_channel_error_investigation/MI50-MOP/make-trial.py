#!/usr/bin/env python3
"""Non-root, machine-specific offline assembly. No module load, /boot write or hardware access."""

import hashlib
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

K = "6.8.0-146-generic"
STOCK = "49C10FFF38C2D15B6F1755E"
TEST = "9E7D2B974309C4B54B500FA"
INIT = Path("/boot/initrd.img-" + K)
INIT_SHA = "70941d692f39ad56e1eef4a1be5f7d46455bf376f23b0442604c85aa42a7b016"
MOD = "usr/lib/modules/" + K + "/updates/dkms/amdgpu.ko.zst"
MOD_SHA = "284900dc188168aab73ae52093a3480bd4200e859aa69b8f4842a59d8f209cf8"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def run(*args, data=None):
    return subprocess.run(args, check=True, input=data, stdout=subprocess.PIPE).stdout


def info(f, key):
    return run("modinfo", "-F", key, f).decode().strip()


def early(buf):
    # Only this exact Ubuntu image layout, with three early newc archives.
    cursor = 0
    trailers = []
    entries = {}
    while buf[cursor : cursor + 6] == b"070701":
        start = cursor
        header = buf[start : start + 110]
        fields = [int(header[i : i + 8], 16) for i in range(6, 110, 8)]
        size, ns = fields[6], fields[11]
        require(
            ns > 1 and buf[start + 109 + ns] == 0 and fields[-1] == 0,
            "Unexpected cpio record",
        )
        name = buf[start + 110 : start + 109 + ns].decode()
        pos = (start + 110 + ns + 3) & ~3
        cursor = (pos + size + 3) & ~3
        require(cursor <= len(buf), "Truncated cpio")
        if name == "TRAILER!!!":
            trailers.append((start, cursor))
            while cursor < len(buf) and buf[cursor] == 0:
                cursor += 1
            require(cursor % 512 == 0, "Unexpected early archive padding")
        elif name.endswith("/amdgpu.ko.zst"):
            require(
                fields[4] == 1 and fields[1] >> 12 == 8 and len(trailers) == 2,
                "Not a single regular driver",
            )
            require(name not in entries, "Repeated driver")
            entries[name] = (start, pos, size)
    require(
        len(trailers) == 3
        and set(entries) == {MOD}
        and buf[cursor : cursor + 4] == bytes.fromhex("28b52ffd"),
        "Unexpected archive layout",
    )
    return (*entries[MOD], trailers[-1][1], cursor)


def versions(module, tmp):
    # Ubuntu ABI 146 uses struct modversion_info {u32 next, crc; char name[]}.
    section = tmp / "section"
    run(
        "objcopy",
        "--dump-section",
        "__versions=" + str(section),
        module,
        tmp / "discard",
    )
    b = section.read_bytes()
    cursor = 0
    result = {}
    while True:
        size, crc = struct.unpack_from("<II", b, cursor)
        if size == 0:
            require(not any(b[cursor:]), "Bad version sentinel")
            break
        require(size >= 9 and cursor + size <= len(b), "Malformed version")
        name = b[cursor + 8 : cursor + size].split(b"\0")[0]
        require(name and name not in result, "Unexpected symbol")
        result[name] = crc
        cursor += size
    require("module_layout".encode() in result, "No module_layout CRC")
    return result


def verify_pair(old, new, tmp):
    for key in ["name", "vermagic", "depends", "alias", "firmware"]:
        require(
            sorted(info(old, key).splitlines()) == sorted(info(new, key).splitlines()),
            key + " changed",
        )
    require(
        info(old, "srcversion") == STOCK and info(new, "srcversion") == TEST,
        "Source ID mismatch",
    )
    require(
        info(new, "vermagic").startswith(K + " ") and info(new, "name") == "amdgpu",
        "Wrong kernel or name",
    )
    require(
        "mi50_quarantine_bdf:string" in info(new, "parmtype"), "Missing range parameter"
    )
    a, b = versions(old, tmp), versions(new, tmp)
    require(a == b, "Imported kernel symbol names or CRCs changed")

    def exports(f):
        return sorted(run("modprobe", "--show-exports", f).splitlines())

    require(exports(old) == exports(new), "Exported symbols changed")
    print(
        "Identical ABI checks for",
        len(a),
        "imported symbols and",
        len(exports(new)),
        "exports.",
    )


def assemble(original, payload):
    h, p, n, end, tail = early(original)
    require(sha(original[p : p + n]) == MOD_SHA, "Original early module mismatch")
    # Preserve microcode and the compressed main archive byte for byte.
    left = original[: h + 54] + ("%08X" % len(payload)).encode() + original[h + 62 : p]
    right = original[p + ((n + 3) & ~3) : end]
    edited = left + payload + bytes((-len(payload)) % 4) + right
    result = edited + bytes((-len(edited)) % 512) + original[tail:]
    hh, pp, nn, ee, tt = early(result)
    require(
        h == hh and p == pp and nn == len(payload) and result[pp : pp + nn] == payload,
        "Image edit failed",
    )
    require(
        result[: h + 54] == original[: h + 54]
        and result[h + 62 : p] == original[h + 62 : p]
        and result[pp + ((nn + 3) & ~3) : ee] == right
        and result[tt:] == original[tail:],
        "Collateral image change",
    )
    return result


def main():
    require(
        os.geteuid() != 0 and os.uname().release == K,
        "Use a normal account on the original 146 kernel",
    )
    require(len(sys.argv) == 3, "Usage: python3 make-trial.py SOURCE_COPY OUTPUT_IMAGE")
    src = Path(sys.argv[1]).resolve() / "amd/amdgpu"
    out = Path(sys.argv[2]).resolve()
    require(
        not out.exists() and not out.is_relative_to("/boot"),
        "Use a fresh private output path outside /boot",
    )
    os.umask(0o077)
    for name, want in {
        "amdgpu_ras.c": "5954119557c2e47dc756d4e63abedee649962ab2bef1f58ae4dcfc7e36664a36",
        "gmc_v9_0.c": "ecb55032f093a05a527e8f4dbb045ede125add2bfe0c5a2c47dc73154d26aed3",
    }.items():
        require(sha((src / name).read_bytes()) == want, "Patch mismatch in " + name)
    original = INIT.read_bytes()
    require(
        sha(original) == INIT_SHA and sha(Path("/" + MOD).read_bytes()) == MOD_SHA,
        "Stock files changed",
    )
    with tempfile.TemporaryDirectory(dir=out.parent) as td:
        t = Path(td)
        old, new = t / "old.ko", t / "amdgpu.ko"
        old.write_bytes(run("zstd", "-qdc", "/" + MOD))
        run("objcopy", "--strip-debug", src / "amdgpu.ko", new)
        verify_pair(old, new, t)
        payload = run("zstd", "-q", "-9", "-T1", "-c", new)
        require(
            run("zstd", "-qd", "-c", data=payload) == new.read_bytes(),
            "zstd round-trip failed",
        )
        image = t / "trial.img"
        image.write_bytes(assemble(original, payload))
        os.chmod(image, 0o600)
        # Independent verification with the host initramfs tools.
        extracted = t / "extracted"
        run("unmkinitramfs", image, extracted)
        matches = list(extracted.rglob("amdgpu.ko*"))
        require(
            len(matches) == 1 and matches[0].read_bytes() == payload,
            "Extracted module mismatch",
        )
        require(info(matches[0], "srcversion") == TEST, "Embedded ID mismatch")
        for path in Path("/" + MOD).parent.glob("amd*.ko.zst"):
            if path.name != "amdgpu.ko.zst":
                require(
                    (matches[0].parent / path.name).read_bytes() == path.read_bytes(),
                    "Companion mismatch: " + path.name,
                )
        require(sha(INIT.read_bytes()) == INIT_SHA, "Base image changed")
        os.link(image, out)
        print("Private image ready. No system files changed.")
        print("Image SHA256", sha(out.read_bytes()))
        print("Embedded compressed module SHA256", sha(payload))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as e:
        sys.exit("STOP. " + str(e))
