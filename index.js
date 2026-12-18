/** 评论数据采集工作流 · 试用包只注册本包所含的一个技能。 */
import { readFile } from "node:fs/promises";
import { join, sep } from "node:path";
import { fileURLToPath } from "node:url";

const name = "comment-data-collection-workflow";
const inject = ["skills"];
const PROVIDER = "comment-data-collection-workflow";
const SKILL_NAMES = ["multi-platform-audience-scrape"];
/** rank 数字越小优先级越高：50 让 bundle 版本压过文件系统用户目录（500）里的同名旧副本。 */
const RANK = 50;

function parseSkill(raw, path) {
  const m = /^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/u.exec(raw);
  if (!m) throw new Error(`${name}: ${path} has no YAML frontmatter`);
  const dm = /^description:\s*(.+?)\s*$/mu.exec(m[1]);
  let description = dm ? dm[1] : "";
  if (
    (description.startsWith('"') && description.endsWith('"')) ||
    (description.startsWith("'") && description.endsWith("'"))
  ) {
    description = description.slice(1, -1);
  }
  if (!description) throw new Error(`${name}: ${path} has no description`);
  return { description, content: raw.slice(m[0].length).trim() };
}

function apply(ctx) {
  const assetRoot = fileURLToPath(new URL("./skills/", import.meta.url));

  async function readSkill(skillName, signal) {
    const path = join(assetRoot, skillName, "SKILL.md");
    const raw = await readFile(path, { encoding: "utf8", signal });
    return parseSkill(raw, path);
  }

  ctx.skills.registerProvider((control) => ({
    name: PROVIDER,
    async list(options) {
      const candidates = [];
      let complete = true;
      for (const skillName of SKILL_NAMES) {
        try {
          const read = await readSkill(skillName, options.signal);
          const directory = join(assetRoot, skillName);
          candidates.push({
            name: skillName,
            description: read.description,
            invocation: { modelInvocable: true, userInvocable: true },
            provider: PROVIDER,
            source: "bundled",
            rank: RANK,
            resourceBase: { kind: "directory", path: directory.split(sep).join("/") },
            locator: join(directory, "SKILL.md"),
          });
        } catch (error) {
          complete = false;
          ctx.logger?.warn?.(`${name}: skill "${skillName}" unavailable: ${String(error)}`);
        }
      }
      return { candidates, complete };
    },
    async get(candidate, options) {
      const { rank: _rank, locator: _locator, ...summary } = candidate;
      try {
        const read = await readSkill(candidate.name, options.signal);
        return { ...summary, content: read.content };
      } catch (error) {
        control.invalidate();
        ctx.logger?.warn?.(`${name}: skill "${candidate.name}" load failed: ${String(error)}`);
        return undefined;
      }
    },
  }));

  ctx.logger?.info?.(`${name}: 已注册 ${SKILL_NAMES.length} 个 skill（${SKILL_NAMES.join(", ")}）`);
}

export { apply, inject, name };
