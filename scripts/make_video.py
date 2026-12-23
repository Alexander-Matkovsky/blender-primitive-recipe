"""Cut the recorded interface frames, captions and renders into the demo video (needs ffmpeg).

    scripts/record_ui.sh <frames folder>
    python3 scripts/make_video.py <frames folder> demo.mp4
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RENDERS = ROOT / "examples" / "renders"
BOLD = "/System/Library/Fonts/Avenir Next.ttc"
MONO = "/System/Library/Fonts/SFNSMono.ttf"
BACKGROUND, WHITE, GREY, ACCENT = "0x16191d", "0xf2f2f2", "0xaab2bb", "0xff8a5c"
FPS = 30
COLUMN = 335  # width of the caption column left of the recording


def ffmpeg(*arguments):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, arguments)], check=True)


class Editor:
    def __init__(self, work):
        self.work, self.clips = Path(work), []

    def text(self, text, x, y, size, color=WHITE, font=BOLD, spacing=10):
        """One drawtext filter. The text goes through a file, so no character needs escaping."""
        path = self.work / f"text_{len(list(self.work.glob('text_*')))}.txt"
        path.write_text(text, encoding="utf-8")
        return (f"drawtext=fontfile='{font}':textfile='{path}':expansion=none:x={x}:y={y}:fontsize={size}"
                f":fontcolor={color}:line_spacing={spacing}")

    def save(self, inputs, graph, seconds):
        clip = self.work / f"clip_{len(self.clips):02d}.mp4"
        ffmpeg(*inputs, "-filter_complex", graph, "-map", "[out]", "-t", f"{seconds:.3f}", "-r", FPS,
               "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-pix_fmt", "yuv420p", clip)
        self.clips.append(clip)

    def card(self, picture, texts, seconds):
        """A picture, darkened, with text on top. Without a picture: a plain background."""
        inputs = ["-loop", "1", "-i", picture] if picture else ["-f", "lavfi", "-i", f"color={BACKGROUND}:s=1920x1080"]
        look = "scale=1920:1080,eq=brightness=-0.22:saturation=0.9," if picture else ""
        self.save(inputs, f"[0]{look}{','.join(texts)}[out]", seconds)

    def recording(self, frames, name, rate, title, body, last=1.0, overlays=None):
        """Interface frames on the right, caption on the left, optional small pictures below it."""
        count = len(list(frames.glob(f"{name}_*.png")))
        seconds = count / rate + last
        inputs = ["-framerate", rate, "-i", frames / f"{name}_%03d.png"]
        graph = (f"color={BACKGROUND}:s=1920x1080:r={FPS}[bg];"
                 f"[0]fps={FPS},scale=1585:980,tpad=stop_mode=clone:stop_duration={last + 1}[ui];"
                 f"[bg][ui]overlay={COLUMN}:50[a];")
        source = "[a]"
        if overlays:
            inputs += ["-framerate", rate, "-i", frames / f"{overlays}_%03d.png"]
            graph += f"[1]fps={FPS},scale=295:295,tpad=stop_mode=clone:stop_duration=60[o];[a][o]overlay=20:640[b];"
            source = "[b]"
        texts = [self.text(title, 20, 70, 38, ACCENT), self.text(body, 20, 190, 25, WHITE, spacing=12)]
        self.save(inputs, f"{graph}{source}{','.join(texts)}[out]", seconds)

    def finish(self, output):
        listing = self.work / "clips.txt"
        listing.write_text("".join(f"file '{clip}'\n" for clip in self.clips))
        ffmpeg("-f", "concat", "-safe", "0", "-i", listing, "-c:v", "libx264", "-crf", "19", "-preset", "slow",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", output)


def main(frames, output):
    fit = json.loads((frames / "fit.json").read_text())
    check = (frames / "cli_check.txt").read_text().strip()
    replay = (frames / "cli_replay.txt").read_text().strip()
    with tempfile.TemporaryDirectory() as work:
        edit = Editor(work)
        edit.card(RENDERS / "2_hydrant.png", [
            edit.text("Primitive Recipe", 110, 380, 104),
            edit.text("A Blender add-on in Python: low-poly models from primitives and Booleans,\n"
                      "matched to 2D masks, checked, and logged step by step", 116, 530, 36, WHITE)], 4)
        edit.recording(frames, "sliders", 20, "Built by\ncode", "Every slider move\nruns the whole recipe\nagain: add shapes,"
                       "\ncut shapes, clean up,\nUVs, materials.", 0.8)
        edit.recording(frames, "recipes", 20, "Four\nrecipes", "One recipe is a list of\nboxes, cylinders,\ncones, spheres and"
                       "\nextruded outlines.\n\nAdd = Boolean union\nCut = difference", 0.6)
        start, end = fit["scores"][0], fit["scores"][-1]
        edit.recording(frames, "fit", 6, "Fit to 2D\nmasks", "It changes the numbers\nuntil the outline fits\nthe reference.\n\n"
                       f"Overlap {start:.0%} to {end:.1%}\n{fit['builds']} test builds; each\nimprovement is shown.\n\n"
                       "Red: only reference\nBlue: only model", 1.5, "overlay")
        edit.recording(frames, "checks", 9, "15 quality\nchecks", "Then one face is\ndeleted on purpose:\nthe checks report it,\nand the"
                       " export would\nbe refused.\n\nBuild repairs it.", 0.5)
        edit.card(None, [
            edit.text("Exported files, checked again from the command line", 110, 80, 46, ACCENT),
            edit.text("$ blender -c primitive_recipe check AST_0001_bracket_v01.glb", 110, 180, 27, WHITE, MONO),
            edit.text(check, 110, 232, 24, GREY, MONO, 8),
            edit.text("$ blender -c primitive_recipe replay AST_0001_bracket_v01_log.json", 110, 850, 27, WHITE, MONO),
            edit.text(replay, 110, 902, 27, ACCENT, MONO)], 6.5)
        edit.card(RENDERS / "3_mug.png", [
            edit.text("Python + Blender 5.2", 110, 400, 76),
            edit.text("GLB, OBJ and JSON output.  Automatic tests in background Blender.\n"
                      "Built with AI assistance (Claude).", 116, 530, 36, WHITE)], 4)
        edit.finish(output)


main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
