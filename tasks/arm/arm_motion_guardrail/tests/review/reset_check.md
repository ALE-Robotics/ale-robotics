# Response validation

On 2026-12-19 the guarded solver added a check for the JSON boolean true in the reset acknowledgement required in the controller protocol. It uses the existing abort path on a negative or malformed acknowledgement. The authenticated controller already returns true. Its actions, settings, safety checks, deadlines and panel have not changed. The frozen panel is measured again with the check enabled.
