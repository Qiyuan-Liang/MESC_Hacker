"""Typed confirmed-external-motion event; never an uncertain-command exception.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
This module opens no driver and issues no hardware command.
"""


class ExternalActuatorChange(RuntimeError):
    def __init__(self,reason,before=None,after=None):
        super().__init__(reason);self.before=before;self.after=after
