{
  pkgs,
  ...
}:
let
  inherit (pkgs) lib fetchFromGitHub;
  inherit (pkgs.python3Packages) buildPythonApplication pythonOlder;

  # safe-eth-py is not in nixpkgs, so we package it here
  safe-eth-py = buildPythonApplication rec {
    pname = "safe-eth-py";
    version = "7.6.0";
    format = "pyproject";

    src = pkgs.fetchFromGitHub {
      owner = "safe-global";
      repo = "safe-eth-py";
      rev = "v${version}";
      hash = "sha256-f1NIIyAMhrpcK42WBpaYDdAtPH/SmrEMjukCSsYq2ZY=";
    };

    nativeBuildInputs = with pkgs.python3Packages; [
      hatchling
    ];

    propagatedBuildInputs = with pkgs.python3Packages; [
      packaging
      py-evm
      requests
      safe-pysha3
      web3
    ];

    doCheck = false;
  };

  # ledgereth - optional dependency (not in nixpkgs)
  ledgereth = buildPythonApplication rec {
    pname = "ledgereth";
    version = "0.10.0";
    format = "pyproject";

    src = pkgs.fetchPypi {
      inherit pname version;
      hash = "sha256-BaPRo8jPKLmRUl0fZzeY4OVwBFEo3UnYSVG0p1S6Pw0=";
    };

    nativeBuildInputs = with pkgs.python3Packages; [
      setuptools
      setuptools-scm
      wheel
    ];

    propagatedBuildInputs = with pkgs.python3Packages; [
      rlp
      eth-account
      eth-utils
    ];

    disabled = pythonOlder "3.8";
    doCheck = false;
    dontCheckRuntimeDeps = true;
  };

in
buildPythonApplication rec {
  pname = "safe-cli";
  version = "1.8.0";
  format = "pyproject";

  src = fetchFromGitHub {
    owner = "safe-global";
    repo = "safe-cli";
    rev = "v${version}";
    hash = "sha256-6E+Gd31Q8hU2hI/mqRxGwu1v07WOrKi753SSnXIIqhc=";
  };

  disabled = pythonOlder "3.10";

  nativeBuildInputs = with pkgs.python3Packages; [
    hatchling
  ];

  propagatedBuildInputs = with pkgs.python3Packages; [
    art
    colorama
    hexbytes
    ledgereth
    prompt-toolkit
    pygments
    requests
    safe-eth-py
    tabulate
    trezor
    typer
    web3
  ];

  # Skip tests if they require additional setup
  doCheck = false;

  pythonImportsCheck = [
    "safe_cli"
  ];

  meta = with lib; {
    description = "Command Line Interface for Safe";
    homepage = "https://github.com/safe-global/safe-cli";
    license = licenses.mit;
    maintainers = with maintainers; [ aldoborrero ];
    mainProgram = "safe-cli";
  };
}
