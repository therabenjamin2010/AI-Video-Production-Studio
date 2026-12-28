"""Three extra high-impact dramatic scenes to place GLASS CROWN squarely at 42–43 minutes."""
from __future__ import annotations

EXTRA_SCENES = {
    3: [
        {
            "scene_id": "scene-011b",
            "slugline": "INT. LEKKI STUDIO — MEMORY FLASHBACK (THREE YEARS EARLIER)",
            "location_id": "okafor-boardroom",
            "time_of_day": "night",
            "ie": "INT",
            "summary": "Amara recalls her late father's final lesson about why he built Crownhold Meridian and trusted her with his fountain pen.",
            "lines": [
                ("NARRATOR", "Memory refuses to obey locked doors. Sitting beside the glowing blue ledger in the dark Lekki apartment, Amara remembers the last quiet night she ever spent inside her father's study before his stroke.", "amara_reflection", "zoom_in", 2.0),
                ("EMEKA", "I remember the exact evening Chief Okafor handed me the sealed envelope in Ikoyi. He told me: 'Emeka, my daughter builds things with her hands and trusts people with her heart. Keep this instrument invisible until the day someone mistakes her kindness for weakness.'", "desk_pen_glasses", "pan_right", 2.0),
                ("NARRATOR", "On the rainy veranda three years ago, Chief Adewale Okafor had pressed the antique gold-and-black fountain pen into Amara's palm—the exact pen Tunde would later use to stage a forgery.", "desk_pen_glasses", "zoom_in", 1.8),
                ("AMARA", "I laughed when he told me a marriage certificate should never sit above a corporate charter. I told him Tunde carried my laptop bags when no investor would even return my emails. I told him loyalty doesn't need armor.", "amara_exile_rain", "drift", 1.9),
                ("NARRATOR", "In her memory, her father had only smiled softly, tapped the mahogany desk twice, and looked out over the dark lagoon lights.", "skyline_night", "pan_left", 1.8),
                ("AMARA", "And now I finally understand why you didn't argue with me, Daddy. Some lessons cannot be borrowed. You only learn the weight of a crown the night somebody tries to lift it off your head.", "amara_closeup", "zoom_in", 2.2),
            ],
        }
    ],
    4: [
        {
            "scene_id": "scene-013b",
            "slugline": "INT. IKOYI PRIVATE MEMBERS LOUNGE — RAIN OUTSIDE",
            "location_id": "ikoyi-lounge",
            "time_of_day": "night",
            "ie": "INT",
            "summary": "Amara insists the revenge strike spare OkaforPay's four hundred ordinary workers and sets the moral stakes against Tunde's recklessness.",
            "lines": [
                ("DAVID", "Before we execute the default trigger on Friday night, understand the blast radius. Any hostile reversal triggers a forty-eight-hour press storm. Your board can stabilize within seventy-two hours—if we lock in bridge liquidity tonight.", "skyline_rain", "zoom_in", 1.8),
                ("AMARA", "Then lock it in. Put my personal Crownhold reserve behind the payroll account before Monday morning. Not one engineer, not one customer support agent, not one security guard misses a single naira because three arrogant people in suits forgot how to act like adults.", "amara_crimson_power", "pan_left", 1.8),
                ("EMEKA", "You could easily wipe the float, liquidate the Lagos office, and retire to Lisbon tomorrow morning richer than both of them combined. Why carry the headache of rebuilding a wounded company?", "desk_pen_glasses", "zoom_in", 1.7),
                ("AMARA", "Because running away lets Tunde keep the story. If I sell the tower, people whisper that the founder broke under pressure and cashed out. If I walk back through the front lobby, protect every worker's paycheck, and keep the lights on—nobody in this city ever questions who built OkaforPay again.", "amara_gala", "zoom_in", 2.0),
                ("DAVID", "That is the difference between a predator and a builder, Barrister. Predators eat the furniture. Builders own the land.", "skyline_tower_zoom", "drift", 1.9),
            ],
        }
    ],
    7: [
        {
            "scene_id": "scene-021b",
            "slugline": "EXT. VICTORIA ISLAND WATERFRONT — EARLY MORNING",
            "location_id": "vi-skyline",
            "time_of_day": "dawn",
            "ie": "EXT",
            "summary": "Amara pauses in silence before the dawn skyline, sending a quiet directive that begins OkaforPay's next chapter.",
            "lines": [
                ("NARRATOR", "Beneath the rising sun, Victoria Island wakes slowly—delivery trucks humming past gleaming glass, joggers tracing the waterfront walkway, fishermen pushing wooden canoes across molten gold ripples.", "skyline_dawn", "pan_right", 2.2),
                ("AMARA", "My mother used to say that when you scrub a burnt pot clean, the metal underneath shines harder than the day you bought it. Maybe five years of peace was never meant to teach me how to trust. Maybe it was meant to teach me what is worth defending.", "amara_dawn_resolve", "zoom_in", 2.0),
                ("NARRATOR", "By six-thirty, the legal courier confirms both formal indictments are filed. Tunde Balogun's name is stripped from every registry. Zainab Bello's advisory firm is frozen pending international tracing. And Victor Adeyemi's London partners suspend him before breakfast.", "ui_board_vote", "pan_left", 1.9),
                ("NARRATOR", "In the lobby below, four hundred employees walk through the glass doors to find one calm note waiting on every desk: 'Payroll is protected. The founder is back. Welcome home.'", "skyline_dawn", "zoom_out", 2.2),
            ],
        }
    ],
}


def merge_acts(acts_1_4, acts_5_7):
    combined = []
    for act in acts_1_4 + acts_5_7:
        a = dict(act)
        a["scenes"] = list(act["scenes"])
        extras = EXTRA_SCENES.get(a["act_number"], [])
        if extras:
            # Insert right before the final scene of the act for natural dramatic arc
            a["scenes"] = a["scenes"][:-1] + extras + [a["scenes"][-1]]
        combined.append(a)
    return combined
