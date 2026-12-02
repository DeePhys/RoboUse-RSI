# Upstream sources

When searching for a method that uses an upstream version, source code, or third-party license, you can use the two lists below. Distribution statements and original copyright notices are found in [THIRD_PARTY_NOTICES.md](../../THIRD_PARTY_NOTICES.md) and [NOTICE](../../NOTICE).

| File | Content |
| --- | --- |
| [integration-sources.json](integration-sources.json) | Fixed version of the code to be imported, file/module mapping, modifications, and exclusion ranges; independent design reference boundaries |
| [license-inventory.json](license-inventory.json) | Search for applicable license files and unresolved terms by method, benchmark, strategy, and downloaded resources. |

`upstream_files` are relative to the upstream repository, `locations` and `license_file` are relative to the RoboUse-RSI root directory; `module_mapping` uses Python module names. `design_reference_files` refer to design references at the top level `design_references` and do not represent source code copies. `license_sha256` validates the license text distributed, and `upstream_license_sha256` records the upstream license.

When integrating, update the corresponding records, retain original copyright and applicable notices, and clearly indicate modifications. The common root directory under Apache-2.0 terms is `LICENSE`, while separate MIT declarations for different authors are preserved in `licenses/`. Any license that is not clearly defined must be recorded accurately.

To determine the actual source code version downloaded by the installer, refer to the [Environment Source List](../../environment/sources/); to locate model weights and task packages, refer to the [Asset List](../../assets/manifests/). When maintaining the release package, the `license-files` field in `pyproject.toml` controls the license files included with the package, and `tests/test_license_inventory.py` can verify whether the registered items correspond to the files.
