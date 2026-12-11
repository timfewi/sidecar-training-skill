{
  ml ? false,
}:
let
  pin = (builtins.fromJSON (builtins.readFile ../../flake.lock)).nodes.nixpkgs.locked;
  pkgs = import (builtins.fetchTree pin) { system = "x86_64-linux"; };
  kernel = pkgs.linux;
  python = pkgs.python313.withPackages (p: [
    p.torch
    p.transformers
    p.peft
  ]);
  runtime = pkgs.callPackage (pkgs.path + "/nixos/lib/make-squashfs.nix") {
    storeContents = [
      python
      pkgs.busybox
    ];
    comp = "zstd -Xcompression-level 2";
  };
  modules = pkgs.makeModulesClosure {
    kernel = kernel.modules;
    firmware = pkgs.emptyDirectory;
    rootModules = [
      "virtio_mmio"
      "virtio_blk"
      "squashfs"
      "9p"
      "9pnet_virtio"
    ];
  };
  init = pkgs.writeScript "init" ''
    #!${pkgs.busybox}/bin/sh
    export PATH=${pkgs.busybox}/bin
    mount -t devtmpfs devtmpfs /dev
    mount -t proc proc /proc
    mount -t sysfs sysfs /sys
    mkdir /tmp /run /dev/shm /etc /work
    chmod 1777 /tmp /dev/shm
    export HOME=/tmp LANG=C.UTF-8
    cd /work
    ${
      if ml then
        ''
          set -e
          while read -r mod; do ${pkgs.kmod}/bin/insmod "$mod"; done < ${modules}/insmod-list
          share() {
            mkdir -p "/$1"
            mount -t 9p -o "trans=virtio,version=9p2000.L,msize=512000,cache=mmap,$2" "$1" "/$1"
          }
          mount -t squashfs -o ro /dev/vda /nix/store
          for tag in model data adapter; do
            if grep -qx "$tag" /sys/bus/virtio/devices/*/mount_tag; then share "$tag" ro; fi
          done
          if grep -qx output /sys/bus/virtio/devices/*/mount_tag; then share output rw; fi
          set +e
          /python/bin/python -B /worker.py
        ''
      else
        ''
          export PATH=${
            pkgs.lib.makeBinPath [
              pkgs.python3
              pkgs.ruff
              pkgs.basedpyright
            ]
          }:$PATH
          python3 -B ${./check.py}
        ''
    }
    reboot -f
  '';
  image = pkgs.makeInitrd {
    compressor = "zstd";
    compressorArgs = [ "-2" ];
    contents = [
      {
        object = init;
        symlink = "/init";
      }
    ];
  };
in
pkgs.runCommand "sidecar-microvm" { } ''
  mkdir "$out"
  ln -s ${kernel}/bzImage "$out/kernel"
  ln -s ${image}/initrd "$out/initrd"
  ln -s ${pkgs.qemu_kvm}/bin/qemu-system-x86_64 "$out/qemu"
  ln -s ${pkgs.cpio}/bin/cpio "$out/cpio"
  ${pkgs.lib.optionalString ml ''
    ln -s ${runtime} "$out/runtime"
    ln -s ${python} "$out/python"
  ''}
''
