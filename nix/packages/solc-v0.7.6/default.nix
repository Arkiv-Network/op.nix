{
  pkgs,
  inputs,
  ...
}:
let
  # Get the old nixpkgs that had working solc 0.7.x
  oldPkgs = inputs.nixpkgs-solc-0-7.legacyPackages.${pkgs.system};

  # Override to version 0.7.6
  solc_0_7_6 = oldPkgs.solc_0_7.overrideAttrs (_old: rec {
    version = "0.7.6";
    src = pkgs.fetchzip {
      url = "https://github.com/ethereum/solidity/releases/download/v${version}/solidity_${version}.tar.gz";
      sha256 = "sha256-TTFtuRnz4obTxGk69eEgpcWoPglXcRr/3xlfpEnAwFY=";
    };
    doCheck = false;
  });
in
solc_0_7_6
