# Every EDA and build tool comes from one nixpkgs commit
{ system ? builtins.currentSystem }:
let
  pkgs = import (builtins.fetchTarball {
    url = "https://github.com/NixOS/nixpkgs/archive/02a9f7a576edafdffba565cbfd9fabf5996e88f6.tar.gz";
  }) { inherit system; };
in
pkgs.buildEnv {
  name = "eda-tools";
  ignoreCollisions = true;
  paths = with pkgs; [
    verilator yosys openroad bazel_9 ansible
    gcc gnumake python3 perl
    bashInteractive coreutils gnused gnugrep gawk findutils diffutils
  ];
}
