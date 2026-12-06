"""No-cost mock adapter for testing without downloading or running a model."""
from generation.image import ImageGenerationRequest, ImageGenerationResult

class MockImageAdapter:
    name = "mock"
    def generate(self, request: ImageGenerationRequest) -> ImageGenerationResult:
        request.validate()
        return ImageGenerationResult(
            job_id=request.job_id, backend=self.name, status="simulated",
            message="Request validated. No image was generated and no output file was created.",
        )
