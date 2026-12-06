{ inputs, pkgs, ... }:
let
  system = pkgs.stdenv.hostPlatform.system;
in
{
  devenv.latestVersion = "2.4.0";

  packages = [
    inputs.project-check.packages.${system}.project-check
    pkgs.age
    pkgs.bashInteractive
    pkgs.basedpyright
    pkgs.coreutils
    pkgs.deadnix
    pkgs.git
    pkgs.husky
    pkgs.jq
    pkgs.just
    pkgs.nix
    pkgs.nixfmt
    pkgs.biome
    pkgs.python3
    pkgs.ripgrep
    pkgs.secretspec
    pkgs.shfmt
    pkgs.sops
    pkgs.ruff
    pkgs.statix
    pkgs.uv
  ];
}
