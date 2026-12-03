import type { LocalSrtCuePreview, LocalSrtInspection } from "@/types";

const TIMECODE_REGEX =
  /^(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})/;

function toMs(h: string, m: string, s: string, ms: string): number {
  return (
    Number(h) * 3_600_000 +
    Number(m) * 60_000 +
    Number(s) * 1_000 +
    Number(ms)
  );
}

function detectLanguageHeuristic(sampleText: string): string {
  const lower = ` ${sampleText.toLowerCase()} `;
  const score = (words: string[]) =>
    words.reduce((acc, w) => acc + (lower.includes(` ${w} `) ? 1 : 0), 0);

  const en = score(["the", "and", "you", "that", "what", "have", "this", "not", "are", "with"]);
  const fr = score(["les", "des", "est", "pas", "que", "vous", "nous", "dans", "pour", "avec"]);
  const es = score(["los", "las", "que", "por", "para", "con", "una", "como", "pero", "estoy"]);
  const de = score(["der", "die", "das", "und", "nicht", "ich", "ist", "sie", "wir", "mit"]);

  const candidates: [string, number][] = [
    ["en", en],
    ["fr", fr],
    ["es", es],
    ["de", de],
  ];
  candidates.sort((a, b) => b[1] - a[1]);
  return candidates[0][1] > 0 ? candidates[0][0] : "en";
}

export function inspectSrtContent(
  fileName: string,
  fileSize: number,
  rawContent: string
): LocalSrtInspection {
  const normalized = rawContent.replace(/^\uFEFF/, "").replace(/\r\n/g, "\n").trim();
  if (!normalized) {
    return {
      fileName,
      fileSize,
      totalCues: 0,
      invalidTimings: 0,
      detectedLanguage: "en",
      previewCues: [],
      errors: ["Le fichier SRT est vide."],
    };
  }

  const blocks = normalized.split(/\n{2,}/);
  const previewCues: LocalSrtCuePreview[] = [];
  const errors: string[] = [];
  const sampleTexts: string[] = [];
  let totalCues = 0;
  let invalidTimings = 0;

  for (let i = 0; i < blocks.length; i += 1) {
    const lines = blocks[i]
      .split("\n")
      .map((l) => l.trim())
      .filter(Boolean);
    if (lines.length < 2) continue;

    let timingIdx = 0;
    let sequence = totalCues + 1;

    if (/^\d+$/.test(lines[0])) {
      sequence = Number(lines[0]);
      timingIdx = 1;
    }

    const timingLine = lines[timingIdx] ?? "";
    const match = TIMECODE_REGEX.exec(timingLine);
    const text = lines.slice(timingIdx + 1).join(" ").trim();

    if (!match) {
      invalidTimings += 1;
      if (errors.length < 3) {
        errors.push(`Bloc #${i + 1} : format de timestamp invalide.`);
      }
      continue;
    }

    const startMs = toMs(match[1], match[2], match[3], match[4]);
    const endMs = toMs(match[5], match[6], match[7], match[8]);
    const validTiming = endMs >= startMs;
    if (!validTiming) {
      invalidTimings += 1;
      if (errors.length < 3) {
        errors.push(`Sous-titre #${sequence} : fin antérieure au début.`);
      }
    }

    totalCues += 1;
    if (sampleTexts.length < 25 && text) {
      sampleTexts.push(text);
    }

    if (previewCues.length < 6) {
      previewCues.push({
        sequence,
        startTime: `${match[1]}:${match[2]}:${match[3]},${match[4]}`,
        endTime: `${match[5]}:${match[6]}:${match[7]},${match[8]}`,
        text: text || "(vide)",
        validTiming,
      });
    }
  }

  if (totalCues === 0 && errors.length === 0) {
    errors.push("Aucun bloc de sous-titre valide détecté dans ce fichier.");
  }

  return {
    fileName,
    fileSize,
    totalCues,
    invalidTimings,
    detectedLanguage: detectLanguageHeuristic(sampleTexts.join(" ")),
    previewCues,
    errors,
  };
}
