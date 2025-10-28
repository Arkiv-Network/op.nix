{
  pkgs,
  ...
}:
let
  inherit (pkgs) lib;
  inherit (pkgs.python3Packages) buildPythonApplication pythonOlder;

in
buildPythonApplication {
  pname = "op-saifu";
  version = "0.1.0";
  format = "other";

  src = ./.;

  disabled = pythonOlder "3.10";

  propagatedBuildInputs = with pkgs.python3Packages; [
    click
    questionary
    rich
    web3
  ];

  dontBuild = true;
  dontConfigure = true;

  installPhase = ''
    runHook preInstall

    mkdir -p $out/bin
    install -Dm755 ${./saifu.py} $out/bin/op-saifu

    # Wrap the script to ensure dependencies are available
    wrapProgram $out/bin/op-saifu \
      --prefix PYTHONPATH : "$PYTHONPATH"

    runHook postInstall
  '';

  nativeBuildInputs = with pkgs; [
    makeWrapper
  ];

  # Skip tests for now
  doCheck = false;

  meta = with lib; {
    description = "Transfer all privileged roles to a Gnosis SAFE multisig";
    homepage = "https://github.com/Arkiv-Network/op.nix";
    license = licenses.mit;
    maintainers = with maintainers; [ aldoborrero ];
    mainProgram = "op-saifu";
    platforms = platforms.unix;
  };
}
