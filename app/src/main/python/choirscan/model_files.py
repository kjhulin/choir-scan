"""Where the app downloads homr's model zips from, and their SHA-256 checksums.

MIRROR_URL is a release in this repository holding byte-for-byte copies of homr's zips
(made by .github/workflows/mirror-models.yml from the list below), so a change to homr's own
release can't break installs. HOMR_URL is the original, tried when the mirror fails. Every
download is checked against the size and checksum here, wherever it came from.

To add a model (e.g. after a homr upgrade): add its zip with `sha256sum` and size in bytes,
merge, then run the "Mirror models" workflow (it also runs on a push to main that changes
this file). Plain data only: the workflow reads this file without the rest of the package.
"""

MIRROR_URL = "https://github.com/kjhulin/choir-scan/releases/download/models-1/"
HOMR_URL = "https://github.com/liebharc/homr/releases/download/onnx_checkpoints/"

# zip name -> (sha256, size in bytes)
ZIPS: dict[str, tuple[str, int]] = {
    "segnet_308-3296ccd40960f90ca6ab9c035cca945675d30a0f.zip": (
        "1d4277354a8397a6830ef1279232e6d989c2d254b7451525e53ff3d3754b1f70", 53214519),
    "numbers_v1.zip": (
        "9e110413494360be33db1653a403df90085f2cf3e73e6b34cfa7519fdd027473", 13227995),
    # homr v0.7.1 transformer
    "encoder_pytorch_model_509-2293bba14bfea47d9d28411339362af15fce4c31.zip": (
        "d1c89a93a83a85a7a6980da624b60eb58c18ad453e7d72714b87d1265ea17d5b", 48281161),
    "decoder_pytorch_model_509-2293bba14bfea47d9d28411339362af15fce4c31.zip": (
        "3875da31b68c8f4a8a0c875760a6476bf96a7b5bc25d3c020a05610c709dcf64", 37824782),
    # homr main: transformer 617 and the system-grouping models
    "encoder_pytorch_model_617-b37c78a93962ecd3b4d64c17c1e4e9452e695497.zip": (
        "788a5a12836a4ec650ce1003f804ca9bcedfef748a2731bae403fd7be950cf89", 48274504),
    "decoder_pytorch_model_617-b37c78a93962ecd3b4d64c17c1e4e9452e695497.zip": (
        "92de68e9e5c83164e23c65b8e07f6ace3cc8df86eac26635bceeed7e6a33c978", 38458614),
    "staff_relations_pdmx2-cc40992a36690003f7ed2bebe197016f19242fa6.zip": (
        "d661c4c5b01d59e5a7a62d5d2f6e85ca59f511f752803fccbb71ec1fdc637034", 1454422),
    "staff_pieces_h1-165e413e0edb2d8d2486e2bface8f345e6641ec9.zip": (
        "fab3364f98cb161ca7bbbd4ad71f0770b038b92a319a9fdd4604c3c745e34eb3", 1272760),
}


def source(onnx_name: str) -> dict[str, object]:
    """Download info for one model file: urls to try in order, and the zip's checksum and size."""
    zip_name = onnx_name.split(".")[0] + ".zip"
    sha, size = ZIPS.get(zip_name, ("", 0))
    urls = [MIRROR_URL + zip_name] if sha else []  # only zips the mirror workflow copied
    urls.append(HOMR_URL + zip_name)
    return {"file": onnx_name, "url": urls[0], "urls": urls, "sha256": sha, "size": size}
