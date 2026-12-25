class PipelineError(Exception):
    """A user-facing processing failure (bad file, OCR unavailable, nothing found...).

    Routers turn this into an HTTP 422 with the message shown to the user.
    """

    def __init__(self, message: str, code: str = "pipeline_error"):
        super().__init__(message)
        self.message = message
        self.code = code
