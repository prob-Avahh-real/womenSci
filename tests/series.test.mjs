import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const EPISODES_DIR = path.join(ROOT, "episodes");
const PIPELINE_DIR = path.join(ROOT, "pipeline");

test("12-episode season configuration and visual palette invariants", () => {
  const cfg = JSON.parse(fs.readFileSync(path.join(PIPELINE_DIR, "config.json"), "utf8"));
  assert.equal(cfg.season_episodes, 12, "season must be configured for 12 episodes");
  assert.equal(cfg.aspect_ratio, "16:9");
  assert.equal(cfg.resolution, "1920x1080");
  assert.ok(typeof cfg.voice === "string" && cfg.voice.length > 0);

  for (const [key, hex] of Object.entries(cfg.palette)) {
    assert.match(hex, /^#[0-9A-Fa-f]{6}$/, `palette.${key} must be a 6-digit hex color`);
  }
});

test("EP01 Wu Jianxiong script, markdown storyboard, and 13-shot JSON manifest are complete", () => {
  const rawTxt = fs.readFileSync(path.join(EPISODES_DIR, "ep01-wu-jianxiong.txt"), "utf8");
  const lines = rawTxt
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter(Boolean);
  const kwHeader = lines.find((l) => /^#\s*keywords?\s*[:：]/i.test(l));
  assert.ok(kwHeader, "narration script must declare # keywords: header for subtitle highlighting");

  const spoken = lines.filter((l) => !l.startsWith("#"));
  assert.equal(spoken.length, 19, "EP01 narration should have 19 spoken lines matching shots 1..19");
  assert.ok(spoken.some((l) => l.includes("吴健雄")));
  assert.ok(spoken.some((l) => l.includes("钴-60")));

  const shotsManifest = JSON.parse(
    fs.readFileSync(path.join(EPISODES_DIR, "ep01-wu-jianxiong-shots.json"), "utf8")
  );
  assert.equal(shotsManifest.episode_id, "ep01");
  assert.equal(shotsManifest.shots.length, 13);

  let durationSum = 0;
  shotsManifest.shots.forEach((shot, idx) => {
    assert.equal(shot.shot, idx + 1, "shot numbering must be strictly sequential 1..13");
    assert.ok(shot.target_duration_sec > 0, `shot ${shot.shot} must have positive duration`);
    assert.ok(shot.prompt && shot.prompt.length >= 10, `shot ${shot.shot} prompt must be non-empty`);
    durationSum += shot.target_duration_sec;
  });
  assert.ok(durationSum >= 120 && durationSum <= 180, `unexpected total shot duration ${durationSum}s`);

  const ep01Md = fs.readFileSync(path.join(EPISODES_DIR, "ep01-wu-jianxiong.md"), "utf8");
  assert.ok(ep01Md.length > 500);
  const shot09Canvas = fs.readFileSync(path.join(EPISODES_DIR, "ep01-shot09-canvas.html"), "utf8");
  assert.match(shot09Canvas, /<canvas/i);
});

test("EP02 selection & multi-disciplinary series roadmap and pipeline modules are non-empty", () => {
  const ep02 = fs.readFileSync(path.join(EPISODES_DIR, "ep02-selection.md"), "utf8");
  assert.match(ep02, /EP02/);
  for (const scientist of ["屠呦呦", "林巧稚", "何泽慧", "王承书", "韦钰"]) {
    assert.ok(ep02.includes(scientist), `series roster should include ${scientist}`);
  }

  for (const py of ["tts.py", "fit_clips.py", "canvas_mirror.py", "cards.py", "render.py"]) {
    const full = path.join(PIPELINE_DIR, py);
    assert.ok(fs.existsSync(full) && fs.statSync(full).size > 200, `pipeline/${py} must exist`);
  }
});
