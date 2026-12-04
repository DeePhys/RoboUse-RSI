# Adapted from HexaShell (Apache-2.0); see THIRD_PARTY_NOTICES.md#hexashell.
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "python",
            "description": (
                "Run Python code in your persistent session (`robot`, `np` and `math` are defined; "
                "variables stay between calls). Returns what the code printed, the value of a final "
                "expression, and any error. Pictures from robot.look() follow the result."
            ),
            "parameters": {
                "type": "object",
                "properties": {"code": {"type": "string", "description": "Python code to run."}},
                "required": ["code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "finish",
            "description": (
                "End the episode now; the scene is judged as it is. The episode ends by itself the moment "
                "the task is complete, so only call this when nothing you can still do would raise the "
                "score."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "status": {
                        "type": "string",
                        "enum": ["no_budget", "stuck", "keep_partial"],
                        "description": (
                            "no_budget: what is left cannot cover another attempt; stuck: no way "
                            "forward; keep_partial: more attempts would risk the partial result."
                        ),
                    },
                    "summary": {
                        "type": "string",
                        "description": "What was achieved and what is missing.",
                    },
                },
                "required": ["status", "summary"],
            },
        },
    },
]

NUDGE = (
    "The episode is still running, so the task is not complete yet (it ends by itself the moment it is). "
    "Continue with the python tool; call finish only if nothing you can still do would raise the score."
)
