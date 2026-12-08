// SalesCopilot 演示视频拼接脚本
// 说明：
//   - 素材目录：D:\deepseek\创作2\video（期望文件：场1.mp4 场2.mp4 场3.mp4 [场35.mp4 结尾.mp4]）
//   - 同名文件替换后重跑即可（如重录的场2.mp4 直接覆盖）
//   - 拼接顺序按 ORDER 前缀；内部先暂存为 ASCII 文件名，规避中文路径编码问题
//   - 顶部裁切：CROP_TOP = 28px（实测去掉 Edge 标签栏整条，保留地址栏网址；网址文字带 ~34px 起）
//   - 输出：video\SalesCopilot-演示-A版.mp4
// 用法：node scripts/concat-demo.mjs [裁剪顶部像素数，默认 28，0 表示不裁]
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

const VIDEO_DIR = "D:\\deepseek\\创作2\\video";
const OUT_NAME = "SalesCopilot-演示-A版.mp4";
const ORDER = ["场1", "场2", "场3", "场35", "结尾"];
const CROP_TOP = Number(process.argv[2] ?? 28) || 0;
const ffmpeg =
  "C:\\Users\\lenovo\\AppData\\Local\\Microsoft\\WinGet\\Packages\\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\\ffmpeg-9.0.2-full_build\\bin\\ffmpeg.exe";

const staging = path.join(VIDEO_DIR, ".concat_stage");
fs.mkdirSync(staging, { recursive: true });
fs.mkdirSync(path.dirname(path.join(VIDEO_DIR, OUT_NAME)), { recursive: true });

// 1) 按顺序收集素材
const files = [];
for (const prefix of ORDER) {
  const hit = fs.readdirSync(VIDEO_DIR).find(
    (f) => f.startsWith(prefix) && f.toLowerCase().endsWith(".mp4"),
  );
  if (hit) files.push(hit);
}
if (files.length < 2) {
  console.error("素材不足（至少需要 2 段 mp4）。video 目录当前文件：");
  console.error(fs.readdirSync(VIDEO_DIR).join("\n"));
  process.exit(1);
}
console.log("拼接顺序:");
files.forEach((f, i) => console.log(`  ${i + 1}. ${f}`));

// 2) 逐段裁切顶部（去掉浏览器标签栏）→ 暂存为 ASCII 名 + 写 concat 列表
const listFile = path.join(staging, "list.txt");
const lines = [];
files.forEach((f, i) => {
  const asciiName = `clip${i + 1}.mp4`;
  const src = path.join(VIDEO_DIR, f);
  const dst = path.join(staging, asciiName);
  const filter = CROP_TOP > 0 ? `crop=1920:ih-${CROP_TOP}:0:${CROP_TOP}` : null;
  if (filter) {
    execFileSync(ffmpeg, [
      "-y", "-i", src,
      "-vf", filter,
      "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
      "-c:a", "aac", "-b:a", "160k",
      dst,
    ], { stdio: ["ignore", "inherit", "inherit"] });
  } else {
    fs.copyFileSync(src, dst);
  }
  lines.push(`file '${asciiName}'`);
});
fs.writeFileSync(listFile, lines.join("\n") + "\n", "utf8");

// 3) ffmpeg 拼接（实测：-c copy 因各段时间戳/edit list 差异会失败，直接统一重编码保证可播放）
//    质量：CRF 20 + veryfast，1080p 演示画面近无损，体积适中
const out = path.join(VIDEO_DIR, OUT_NAME);
const args = [
  "-y",
  "-fflags", "+genpts",
  "-f", "concat", "-safe", "0", "-i", listFile,
  "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
  "-c:a", "aac", "-b:a", "160k",
  out,
];
console.log("ffmpeg 拼接中…");
execFileSync(ffmpeg, args, { stdio: ["ignore", "inherit", "inherit"] });

const sizeMB = Math.round(fs.statSync(out).size / 1024 / 1024);
console.log(`完成: ${out} (${sizeMB} MB)`);
fs.rmSync(staging, { recursive: true, force: true });