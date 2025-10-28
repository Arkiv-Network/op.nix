{
  pkgs,
  ...
}:
pkgs.python3Packages.buildPythonApplication {
  pname = "op-releases";
  version = "0.1.0";
  format = "other";

  src = ./.;

  propagatedBuildInputs = with pkgs.python3Packages; [
    click
    diskcache
    natsort
    rich
    platformdirs
  ];

  dontBuild = true;
  dontConfigure = true;

  installPhase = ''
    mkdir -p $out/bin
    cp ${./op-releases.py} $out/bin/op-releases
    chmod +x $out/bin/op-releases

    # Ensure the shebang is properly set
    substituteInPlace $out/bin/op-releases \
      --replace "#!/usr/bin/env python3" "#!${pkgs.python3}/bin/python3"
  '';

  meta = with pkgs.lib; {
    description = "Optimism contract releases scraper - identifies and generates artifact locator URLs for all op-contracts tags";
    homepage = "https://github.com/Arkiv-Network/op.nix";
    license = licenses.mit;
    platforms = platforms.unix;
    maintainers = with maintainers; [ aldoborrero ];
  };
}
