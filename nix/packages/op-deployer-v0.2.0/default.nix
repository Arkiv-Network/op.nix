{
  pkgs,
  ...
}:
with pkgs;
buildGoModule rec {
  pname = "op-deployer";
  version = "0.2.0";

  src = fetchFromGitHub {
    owner = "ethereum-optimism";
    repo = "optimism";
    rev = "op-deployer/v${version}";
    hash = "sha256-ETa7Uqd75HTue8vMRFwHLAruw8Z98CO1ID9FDIKocXM=";
  };

  vendorHash = "sha256-Jj+Tq/8vXkHwvHt02yc7hVl1M4vhAsjpHRhR/HrZiNs=";

  doCheck = false;

  subPackages = [ "op-deployer/cmd/op-deployer" ];

  postInstall = ''
    mv $out/bin/op-deployer $out/bin/op-deployer-v0.2.0
  '';

  meta.mainProgram = "op-deployer-v0.2.0";
}
