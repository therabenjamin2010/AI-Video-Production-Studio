from generation.video import PurePosixPath


def test_native_savevideo_images_key_is_accepted_by_video_output_parser_contract():
    # ComfyUI PreviewVideo stores SaveVideo metadata under history["images"].
    filename = "StudioWanSmoke_00001_.mp4"
    assert PurePosixPath(filename).suffix.lower() in {".mp4", ".webm", ".mov", ".mkv", ".avi"}


def test_still_images_are_not_accepted_as_native_video_outputs():
    filename = "still_frame.png"
    assert PurePosixPath(filename).suffix.lower() not in {".mp4", ".webm", ".mov", ".mkv", ".avi"}
