{
  pkgs,
  ...
}:
with pkgs;
buildGoModule rec {
  pname = "op-deployer";
  version = "0.4.5";

  src = fetchFromGitHub {
    owner = "ethereum-optimism";
    repo = "optimism";
    rev = "op-deployer/v${version}";
    hash = "sha256-9Zu2+uyT4dvQAHGxjLP8VzrWRAwf9DFhlvkDbUMC7Jo=";
  };

  vendorHash = "sha256-rPWMv9zJ9HkDC1iXlM5c7P/XLln5GCeufyj0HB5HJMw=";

  doCheck = false;

  subPackages = [ "op-deployer/cmd/op-deployer" ];

  meta.mainProgram = "op-deployer";
}
