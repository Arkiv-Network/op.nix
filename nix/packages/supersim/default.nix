{
  pkgs,
  ...
}:
pkgs.buildGoModule {
  pname = "supersim";
  version = "0.1.0";

  src = pkgs.fetchFromGitHub {
    owner = "ethereum-optimism";
    repo = "supersim";
    rev = "main";
    sha256 = "sha256-oWQ1OJI3WE1W5Hxz5qnmRDrP79is4R/t0584QGWoPr8=";
  };

  patches = [
    ./skip-anvil-version-check.patch
  ];

  vendorHash = "sha256-ENr4xKASnF2uWkpJoxHcaM2Tbq6L4lbZPp7v5ucFxiI=";

  doCheck = false;

  subPackages = [ "cmd" ];

  postInstall = ''
    mv $out/bin/cmd $out/bin/supersim
  '';

  meta = {
    description = "Local Multi-L2 Development Environment";
    homepage = "https://github.com/ethereum-optimism/supersim";
    license = "MIT";
  };
}
