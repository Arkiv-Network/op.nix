{
  description = "op.nix";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs?ref=nixos-unstable";
    nixpkgs-solc-0-7.url = "github:NixOS/nixpkgs/a78ed5cbdd5427c30ca02a47ce6cccc9b7d17de4";

    blueprint.url = "github:numtide/blueprint";
    blueprint.inputs.nixpkgs.follows = "nixpkgs";

    treefmt-nix.url = "github:numtide/treefmt-nix";
    treefmt-nix.inputs.nixpkgs.follows = "nixpkgs";

    devshell.url = "github:numtide/devshell";
    devshell.inputs.nixpkgs.follows = "nixpkgs";

    kurtosis.url = "github:kurtosis-tech/kurtosis";
  };

  outputs =
    inputs:
    inputs.blueprint {
      inherit inputs;
      prefix = ./nix;
      nixpkgs = {
        config.allowUnfree = true;
      };
    };
}
