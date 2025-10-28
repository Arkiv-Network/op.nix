{
  pkgs,
  ...
}:
with pkgs;
buildGoModule rec {
  pname = "op-deployer";
  version = "0.3.4";

  src = fetchFromGitHub {
    owner = "ethereum-optimism";
    repo = "optimism";
    rev = "op-deployer/v${version}";
    hash = "sha256-z1quqniqYiutPBXADzqrxKHvh5QabP7oqh+E0IbQCjY=";
  };

  vendorHash = "sha256-cpAfTt4IMwlOZi7D1dqzErHUlZkb8fIIhOO6ZSR1u5I=";

  doCheck = false;

  subPackages = [ "op-deployer/cmd/op-deployer" ];

  postInstall = ''
    mv $out/bin/op-deployer $out/bin/op-deployer-v0.3.4
  '';

  meta.mainProgram = "op-deployer-v0.3.4";
}
