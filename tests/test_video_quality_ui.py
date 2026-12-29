import unittest
from pathlib import Path


UI_PATH = Path("studio_ui/static/index.html")
SERVER_PATH = Path("studio_ui/server.py")


class VideoQualityUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = UI_PATH.read_text(encoding="utf-8")
        cls.server = SERVER_PATH.read_text(encoding="utf-8")

    def test_generation_form_exposes_supported_aspect_ratios(self):
        start = self.html.index('id="genAspectRatio"')
        end = self.html.index("</select>", start)
        selector = self.html[start:end]
        for ratio in ("16:9", "9:16", "1:1", "4:5", "3:2", "21:9", "custom"):
            with self.subTest(ratio=ratio):
                self.assertIn(f'value="{ratio}"', selector)

    def test_quality_mode_fits_selected_ratio_inside_model_canvas(self):
        self.assertIn("function applyVideoQualityMode()", self.html)
        self.assertIn('const maxWidth=wan22?(maximum?1280:832):832', self.html)
        self.assertIn('const maxHeight=wan22?(maximum?704:480):480', self.html)
        self.assertIn('const ratioValue=el("genAspectRatio").value', self.html)
        self.assertIn('el("genAspectRatio").onchange=applyVideoQualityMode', self.html)
        self.assertIn('el("aspectRatio").onchange=()=>{el("genAspectRatio").value=el("aspectRatio").value;applyVideoQualityMode();}', self.html)
        self.assertIn("Math.floor((height*ratio)/8)*8", self.html)
        self.assertIn("Math.floor((width/ratio)/8)*8", self.html)

    def test_duration_limit_is_visible_and_checked_before_preparing_video_jobs(self):
        self.assertIn('id="genDurationLimit"', self.html)
        self.assertIn("function updateVideoDurationLimit()", self.html)
        self.assertIn("async function refreshVideoQualityProfile()", self.html)
        self.assertIn('api("/api/generation/quality-profile"', self.html)
        self.assertIn("profile.max_frames===null", self.html)
        self.assertIn('await refreshVideoQualityProfile();if(!updateVideoDurationLimit())', self.html)
        self.assertIn('route == "/api/generation/quality-profile"', self.server)
        self.assertIn('"max_seconds": max_frames / fps if max_frames is not None else None', self.server)

    def test_video_backend_selector_exposes_svd_xt_and_payload(self):
        self.assertIn('id="genVideoBackend"', self.html)
        self.assertIn('value="svd-xt-diffusers"', self.html)
        self.assertIn('video_backend:videoBackend', self.html)
        self.assertIn('el("genVideoBackend").value==="svd-xt-diffusers"', self.html)
        self.assertIn('el("genQualityMode").disabled=true', self.html)

    def test_generation_payload_sends_selected_dimensions_and_quality_mode(self):
        start = self.html.index("async function prepareGenerationJobUi()")
        end = self.html.index("async function approveGenerationJobUi()", start)
        handler = self.html[start:end]
        for field in ("width:Number(el(\"genWidth\").value)",
                      "height:Number(el(\"genHeight\").value)",
                      "quality_mode:el(\"genQualityMode\").value"):
            with self.subTest(field=field):
                self.assertIn(field, handler)


if __name__ == "__main__":
    unittest.main()
