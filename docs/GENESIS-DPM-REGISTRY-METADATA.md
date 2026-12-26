# DUR Genesis local registry metadata

`dur typed registry metadata DIR --sha256 PACKAGE_SHA --budget N`

`dur typed registry verify-metadata DIR --sha256 PACKAGE_SHA --metadata FILE --metadata-sha256 META_SHA --budget N`

These read-only operations locate the package by its independently trusted lowercase SHA-256 digest in the caller's existing local registry. They reuse the existing package metadata admission from Phase80 and return byte-identical canonical DURPKGMETA 1 text or the corresponding verification receipt. They require a valid caller-provided digest and verify the actual package content; selecting an object by its self-declared filename or registry inventory is not independent authentication. Both operations fail if the required local object does not exist. Registry objects with identical names or versions remain individually digest-addressed. No registry discovery, write, network, signature, linking, execution or new package format is implied. Local paths are caller-controlled; no hostile concurrent directory replacement guarantee.

Test: `python3 tools/genesis/qa/dpm_registry_metadata_oracle.py --dur PATH --genesis PATH --reference PRIOR_GENESIS`.
