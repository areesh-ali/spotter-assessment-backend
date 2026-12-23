class PlannerError(Exception):
    def __init__(self, message, status=502, fields=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.fields = fields
