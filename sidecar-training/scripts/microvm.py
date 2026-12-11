"""Launch a fresh, offline QEMU microvm for each operation."""

import functools
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

VM = Path(__file__).resolve().parents[1] / "vm"


@functools.cache
def build(ml):
    return Path(
        subprocess.check_output(
            [
                "nix",
                "build",
                "--no-link",
                "--print-out-paths",
                "-f",
                str(VM),
                "--arg",
                "ml",
                str(ml).lower(),
            ],
            text=True,
        ).strip()
    )


def run(request, **shares):
    ml = bool(shares)
    image = build(ml)
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "request").write_text(json.dumps(request))
        files = ["request"]
        args = [
            image / "qemu",
            "-machine",
            "microvm,accel=kvm",
            "-cpu",
            "host",
            "-nodefaults",
            "-no-reboot",
            "-display",
            "none",
            "-serial",
            "stdio",
            "-nic",
            "none",
            "-m",
            "12288" if ml else "2048",
            "-smp",
            "4" if ml else "2",
            "-kernel",
            image / "kernel",
            "-append",
            "console=ttyS0 quiet panic=-1",
            "-initrd",
            root / "boot",
        ]
        if ml:
            (root / "python").symlink_to((image / "python").resolve())
            shutil.copyfile(VM / "worker.py", root / "worker.py")
            files += ["python", "worker.py"]
            args.extend(
                [
                    "-drive",
                    f"file={image}/runtime,if=none,id=runtime,readonly=on,format=raw",
                    "-device",
                    "virtio-blk-device,drive=runtime",
                ]
            )
            for tag, path in shares.items():
                if path is None:
                    continue
                if not path.is_dir():
                    raise ValueError(f"Missing directory for {tag}")
                name = str(path.resolve()).replace(",", ",,")
                mode = "off" if tag == "output" else "on"
                args.extend(
                    [
                        "-fsdev",
                        f"local,id={tag},path={name},security_model=none,readonly={mode}",
                        "-device",
                        f"virtio-9p-device,fsdev={tag},mount_tag={tag}",
                    ]
                )
        with (root / "boot").open("wb") as stream:
            subprocess.run(
                [image / "cpio", "--quiet", "-o", "-H", "newc", "-R", "0:0"],
                cwd=root,
                input="".join(f + "\n" for f in files).encode(),
                stdout=stream,
                check=True,
            )
            with (image / "initrd").open("rb") as source:
                shutil.copyfileobj(source, stream)
        result = subprocess.run(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            timeout=3600 if ml else 100,
            check=True,
        )
        lines = result.stdout.decode(errors="replace").splitlines()
        replies = [
            line.removeprefix("SIDECAR ")
            for line in lines
            if line.startswith("SIDECAR ")
        ]
        if len(replies) != 1:
            raise RuntimeError("VM failed: " + repr(lines[-12:]))
        return json.loads(replies[0])
