"""Browser checks for provenance of repeated images in retained model context."""

import json

from test_ui_browser import browser as browser


def test_llm_image_captions_keep_duplicate_train_and_live_occurrences(browser):
    client, _ = browser
    shared = {"artifact_ref": "artifacts/shared.jpg", "sha256": "a" * 64}
    current = {"artifact_ref": "artifacts/current.jpg", "sha256": "b" * 64}
    unknown = {"artifact_ref": "artifacts/unknown.jpg", "sha256": "c" * 64}
    images = [
        shared,
        shared,
        {**shared, "artifact_ref": "artifacts/same-bytes.jpg"},
        {**shared, "sha256": "d" * 64},
        current,
        unknown,
        shared,
    ]
    contexts = [
        {"reference": shared, "source": "TRAIN", "step": 0, "current": False},
        {"reference": shared, "source": "LIVE", "step": 411, "current": False},
        {"reference": current, "source": "LIVE", "step": 417, "current": True},
        {"reference": unknown, "source": "unknown", "step": None, "current": False},
    ]
    payload = json.dumps({"prompt": "Retained observations", "images": images})
    options = json.dumps({"imageContext": contexts})
    result = client.evaluate(
        f"(() => {{const view=renderLLMContent({payload}, 'run', 'Model input', {options});"
        "return {captions:[...view.querySelectorAll('figcaption')].map(x=>x.textContent),"
        "alt:[...view.querySelectorAll('img')].map(x=>x.alt)};})()"
    )
    expected = [
        "Expert demonstration · step 0",
        "Episode history · step 411",
        "Source not recorded",
        "Source not recorded",
        "Current observation · step 417",
        "Source not recorded",
        "Source not recorded",
    ]
    assert result["captions"] == expected
    assert result["alt"] == expected


def test_typed_llm_image_captions_use_metadata_only_when_supplied(browser):
    client, _ = browser
    reference = {"artifact_ref": "artifacts/encoded.txt", "sha256": "a" * 64}
    payload = json.dumps({"type": "image", "data": reference})
    options = json.dumps(
        {"imageContext": [{"reference": reference, "source": "LIVE", "step": 0, "current": True}]}
    )
    result = client.evaluate(
        f"[renderLLMContent({payload}, 'run', 'Initial observation', {options}),"
        f"renderLLMContent({payload}, 'run', 'Initial observation'),"
        f"renderLLMContent({payload}, 'run', 'Initial observation', {{imageContext:[]}})]"
        ".map(view=>view.querySelector('figcaption').textContent)"
    )
    assert result == ["Current observation · step 0", "Initial observation", "Source not recorded"]


def test_image_captions_follow_public_occurrences_when_reading_view_reorders_fields(browser):
    client, _ = browser
    reference = {"artifact_ref": "artifacts/shared.jpg", "sha256": "a" * 64}
    payload = json.dumps(
        {
            "images": [reference],
            "messages": [
                {"role": "user", "content": [{"type": "input_image", "image_url": reference}]}
            ],
        }
    )
    options = json.dumps(
        {
            "imageContext": [
                {"reference": reference, "source": "TRAIN", "step": 10, "current": False},
                {"reference": reference, "source": "LIVE", "step": 417, "current": True},
            ]
        }
    )
    captions = client.evaluate(
        f"[...renderLLMContent({payload}, 'run', 'Model input', {options})"
        ".querySelectorAll('figcaption')].map(x=>x.textContent)"
    )
    # The reading view shows messages first, although the public input lists images first.
    assert captions == ["Current observation · step 417", "Expert demonstration · step 10"]


def test_aliased_image_objects_with_conflicting_provenance_remain_unknown(browser):
    client, _ = browser
    captions = client.evaluate(
        "(() => {const ref={artifact_ref:'artifacts/shared.jpg',sha256:'a'};"
        "const options={imageContext:["
        "{reference:ref,source:'TRAIN',step:0,current:false},"
        "{reference:ref,source:'LIVE',step:1,current:true}]};"
        "return [...renderLLMContent({images:[ref,ref]},'run','Model input',options)"
        ".querySelectorAll('figcaption')].map(x=>x.textContent);})()"
    )
    assert captions == ["Source not recorded", "Source not recorded"]
