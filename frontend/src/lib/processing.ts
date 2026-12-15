export type ProcessingMethod =
  | "prompt_edit"
  | "style"
  | "embroidery"
  | "flat_to_3d"
  | "extract_pattern"
  | "watermark_removal"
  | "noise_removal"
  | "upscale"
  | "expand_image"
  | "seamless_loop"
  | "similar_image";

export const DEFAULT_WORKSPACE_METHOD = "extract_pattern" satisfies ProcessingMethod;

export const TUZI_PROMPT_EDIT_MODES = ["tuzi_banana_2k", "tuzi_banana_4k", "tuzi_banana_8k"] as const;
export type TuziPromptEditMode = typeof TUZI_PROMPT_EDIT_MODES[number];
export type PromptEditMode = "standard" | "pro_4k" | "seedream_pro" | TuziPromptEditMode;
export type PromptEditApiModel = Exclude<PromptEditMode, "standard"> | "new" | "original";
export type PromptEditPreset = "seamless_fill" | "remove_background";

export const isTuziPromptEditMode = (mode: PromptEditMode): mode is TuziPromptEditMode =>
  TUZI_PROMPT_EDIT_MODES.some((value) => value === mode);

export const toPromptEditModel = (mode?: PromptEditMode): PromptEditApiModel =>
  !mode || mode === "standard" ? "new" : mode;

export const DEFAULT_UPSCALE_ENGINE = "runninghub_vr2";
export type UpscaleEngine = "meitu_v2" | typeof DEFAULT_UPSCALE_ENGINE | "runninghub_4k_ultra" | "tuzi_8k";

interface ProcessingMethodInfo {
  title: string;
  description: string;
  icon: string;
  examples: string[];
}

export const processingMethodInfo: Record<
  ProcessingMethod,
  ProcessingMethodInfo
> = {
  prompt_edit: {
    title: "AI用嘴改图",
    description:
      "上传需要修改的图片，输入一句中文指令即可完成智能修图，快速得到前后对比效果。",
    icon: "/optimized/AI用嘴改图.webp",
    examples: [
      "上传需要修改的图片（支持JPG/PNG，大图会自动压缩）",
      "确保图片主体清晰，避免重要元素被裁切",
      "用一句话描述想要修改的细节，例如“把裙子换成白色”",
      "点击开始处理，等待AI返回修改后的图片",
      "下载或查看处理前后的对比效果",
    ],
  },
  style: {
    title: "AI矢量化",
    description:
      "使用AI一键将图片变成矢量图，线条清晰，图片还原。助力您的产品设计。",
    icon: "/optimized/AI矢量化转SVG.webp",
    examples: [
      "上传需要矢量化的图片",
      "建议使用背景干净、线条清晰的原图",
      "系统自动分析内容并输出矢量图",
      "AI自动矢量化处理",
      "生成高质量矢量文件",
    ],
  },
  embroidery: {
    title: "AI刺绣",
    description:
      "支持毛线效果与精致刺绣效果两种模式，提供更真实的质感和细腻针脚表现。",
    icon: "/optimized/AI毛线刺绣增强.webp",
    examples: [
      "上传需要刺绣增强的图片",
      "支持多种图片格式，建议使用高分辨率图片",
      "AI智能分析图片内容",
      "生成高质量刺绣效果图",
      "支持4K超高清输出，细节更丰富",
    ],
  },
  flat_to_3d: {
    title: "AI平面转3D",
    description:
      "一键将平面花型转换为立体3D效果，鲜艳配色与精致细节同步增强，适用于布料、家居等场景展示。",
    icon: "/optimized/AI提取花型.webp",
    examples: [
      "上传需要立体化的平面图案或花型",
      "确保主体图案清晰、构图完整，避免严重压缩的图片",
      "AI自动重建立体光影与材质细节",
      "生成鲜艳色彩与精致纹理的3D视觉效果",
      "适合制作产品展示图或效果稿",
    ],
  },
  extract_pattern: {
    title: "AI提取花型",
    description: "自动提取花型并进行高清增强，适合设计应用。",
    icon: "/optimized/AI提取花型.webp",
    examples: [
      "上传包含花型的图片",
      "确保花型主体清晰、光线均匀",
      "系统自动提取核心花型元素并生成高清增强图案",
      "AI智能提取花型元素",
    ],
  },
  watermark_removal: {
    title: "AI智能去水印",
    description:
      "一键去水印。不管是顽固的文字水印、半透明logo水印，都能快捷去除。",
    icon: "/optimized/AI智能去水印.webp",
    examples: [
      "上传带有水印的图片",
      "保持原图清晰，避免过度裁剪",
      "系统自动识别并去除水印",
      "AI自动识别和去除水印",
      "生成无水印的清洁图片",
    ],
  },
  noise_removal: {
    title: "AI布纹去噪",
    description:
      "使用AI快速的去除图片中的噪点、布纹。还可用于对模糊矢量花的高清重绘。",
    icon: "/optimized/进一步处理.webp",
    examples: [
      "上传有噪点或布纹的图片",
      "请提供分辨率尽量高、压缩少的原图",
      "系统自动判断噪音类型并处理",
      "AI智能去除噪点和布纹",
      "生成清晰的高质量图片",
    ],
  },
  upscale: {
    title: "AI高清",
    description: "提供双引擎高清工作流，保持图片细节并增强纹理。",
    icon: "/optimized/AI布纹去噪.webp",
    examples: [
      "上传需要放大的图片",
      "在通用1与通用2之间选择算法",
      "AI智能分析并放大图片",
      "保持原始清晰度和细节",
      "生成高质量高清图片",
    ],
  },
  expand_image: {
    title: "AI扩图",
    description:
      "智能延展图片边缘，自动生成符合原图风格的内容，适合尺寸延展与电商主图设计。",
    icon: "/optimized/AI智能去水印.webp",
    examples: [
      "上传需要扩展的原图",
      "默认四个方向扩展比例为0，可按需调整至30%以内",
      "可填写提示词，引导AI生成扩展部分的风格与内容",
      "等待处理完成，下载扩展后的高清图像",
    ],
  },
  seamless_loop: {
    title: "AI接循环",
    description:
      "将单张图片转换为可无缝平铺的循环图案，并生成网格预览图，便于布料与壁纸设计。",
    icon: "/optimized/AI提取花型.webp",
    examples: [
      "上传需要接循环的图片",
      "可设置拼合度与方向（四周、上下或左右）",
      "支持与扩图组合使用，扩展画布后自动接循环",
      "处理完成后可下载无缝图与网格效果图",
    ],
  },
  similar_image: {
    title: "AI相似图",
    description:
      "上传参考图，调用RunningHub工作流生成风格/构图相近的相似图，适合选款和灵感扩展。",
    icon: "/optimized/AI智能去水印.webp",
    examples: [
      "上传清晰的参考图片，主体尽量完整",
      "大图会自动压缩，超过100MB将拒绝上传",
      "系统会调用相似图工作流生成候选结果",
      "下载生成的相似图片",
    ],
  },
};

export const getProcessingMethodInfo = (method: ProcessingMethod) =>
  processingMethodInfo[method];

// 定义哪些处理方法使用AI模型（支持分辨率设置）
export const AI_MODEL_METHODS: ProcessingMethod[] = [
  "prompt_edit", // AI用嘴改图 - 使用Gemini
  "embroidery", // AI刺绣 - 毛线(Gemini) / 刺绣(RunningHub)
  "flat_to_3d", // AI平面转3D - 使用即梦
  "extract_pattern", // AI提取花型 - 使用Gemini/gpt-image-2-all
  "noise_removal", // AI布纹去噪 - 使用Gemini
  "similar_image", // AI相似图 - RunningHub工作流
];

// 检查方法是否使用AI模型
export const isAIModelMethod = (method: ProcessingMethod): boolean => {
  return AI_MODEL_METHODS.includes(method);
};

const normalizePatternTypeForPricing = (value?: string) => {
  const normalized = (value ?? "general")
    .trim()
    .toLowerCase()
    .replace(/-/g, "_");

  if (
    [
      "general",
      "general1",
      "general_1",
      "general2",
      "general_2",
      "general_model",
    ].includes(normalized)
  ) {
    return "general_1";
  }

  if (
    normalized === "combined" ||
    normalized === "composite"
  ) {
    return "combined";
  }
  if (
    normalized === "combined_t2" ||
    normalized === "composite_t2" ||
    normalized === "t2"
  ) {
    return "combined_t2";
  }
  if (normalized === "denim") {
    return "denim";
  }

  return "general_1";
};

const normalizeGeneralImageCount = (value?: number) => {
  if (value === 1 || value === 2 || value === 4) {
    return value;
  }
  return 4;
};

export const resolvePricingServiceKey = (
  method: ProcessingMethod,
  options?: {
    patternType?: string;
    upscaleEngine?: string;
    numImages?: number;
    promptEditMode?: PromptEditMode;
  },
) => {
  if (method === "prompt_edit") {
    switch (options?.promptEditMode) {
      case "tuzi_banana_8k":
        return "prompt_edit_tuzi_banana_8k";
      case "tuzi_banana_4k":
        return "prompt_edit_tuzi_banana_4k";
      case "pro_4k":
        return "prompt_edit_pro_4k";
      default:
        return "prompt_edit";
    }
  }

  if (method === "extract_pattern") {
    const patternType = normalizePatternTypeForPricing(options?.patternType);
    if (patternType === "general_1") {
      const count = normalizeGeneralImageCount(options?.numImages);
      return `extract_pattern_general_1_${count}img`;
    }
    if (patternType === "combined_t2") {
      const count = normalizeGeneralImageCount(options?.numImages);
      return `extract_pattern_combined_t2_${count}img`;
    }
    return `extract_pattern_${patternType}`;
  }

  if (method === "upscale") {
    const engine = (options?.upscaleEngine ?? DEFAULT_UPSCALE_ENGINE).toLowerCase();
    return `upscale_${engine}`;
  }

  return method;
};
