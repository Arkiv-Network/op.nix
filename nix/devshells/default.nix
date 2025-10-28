{
  pkgs,
  perSystem,
}:
perSystem.devshell.mkShell {
  packages = [
    # flake
    perSystem.self."op-deployer-v0.2.0"
    perSystem.self."op-deployer-v0.3.0"
    perSystem.self."op-deployer-v0.4.5"
    perSystem.self.op-deployer
    perSystem.self.op-releases
    perSystem.self.safe-cli
    perSystem.self.supersim

    # ethereum
    pkgs.foundry

    # other
    pkgs.just
  ];

  env = [
    {
      name = "NIX_PATH";
      value = "nixpkgs=${toString pkgs.path}";
    }
    {
      name = "NIX_DIR";
      eval = "$PRJ_ROOT/nix";
    }
  ];
}
