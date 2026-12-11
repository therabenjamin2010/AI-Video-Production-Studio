from generation.video import _is_video_output


def test_native_savevideo_images_key_accepts_video_files():
    assert _is_video_output("images", "StudioWanSmoke_00001_.mp4")
    assert _is_video_output("images", "clip.webm")


def test_native_savevideo_images_key_rejects_still_images():
    assert not _is_video_output("images", "still_frame.png")
    assert not _is_video_output("images", "frame.jpeg")


def test_legacy_video_and_gif_output_keys_remain_supported():
    assert _is_video_output("videos", "clip.mp4")
    assert _is_video_output("gifs", "clip.gif")
