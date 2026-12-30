import pytest

from crowd_eval import crowd_sample, summarize


def test_crowd_subset_uses_dataset_person_id(tmp_path):
    config = tmp_path / "data.yaml"
    config.write_text("val: images/val\nnames: [boat, person]\n")
    images = tmp_path / "images/val"
    labels = tmp_path / "labels/val"
    images.mkdir(parents=True)
    labels.mkdir(parents=True)
    for key, ids in [("crowd", [0, 1, 1]), ("other", [0, 0, 1])]:
        (images / (key + ".jpg")).touch()
        (labels / (key + ".txt")).write_text(
            "".join(f"{i} 0.5 0.5 0.2 0.2\n" for i in ids)
        )
    assert crowd_sample(config, 2) == [(images / "crowd.jpg", 2)]
    with pytest.raises(ValueError, match="No validation"):
        crowd_sample(config, 4)


def test_count_bias_keeps_direction():
    assert summarize([-4, 0, 1]) == {
        "images": 3,
        "mean_absolute_error": 1.667,
        "mean_signed_error": -1,
        "exact_counts": 1,
    }
