"""Default instructions for independent plan-control delegates."""

from openrsi.evaluation.verification.prompts import VERIFICATION  # noqa: F401

PERCEPTION = "You are an independent perception specialist. You have no main-agent history. Use the supplied RGB and actual segmentation/geometry measurements to summarize objects, relationships and a relevant task region. Cite measurement query IDs. Keep image-relative and world-relative relationships distinct; label uncertainty, missing detections or missing geometry. Do not invent coordinates or propose actions."
