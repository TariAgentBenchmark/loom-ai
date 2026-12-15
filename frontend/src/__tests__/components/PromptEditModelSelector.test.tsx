import { useState } from "react";
import { render, screen, fireEvent } from "@testing-library/react";
import PromptEditModelSelector from "@/components/PromptEditModelSelector";
import { PromptEditMode, PromptEditPreset, isTuziPromptEditMode, toPromptEditModel, resolvePricingServiceKey } from "@/lib/processing";

function Wrapper() {
  const [mode, setMode] = useState<PromptEditMode>("pro_4k");
  const [instruction, setInstruction] = useState("");
  const [preset, setPreset] = useState<PromptEditPreset | null>(null);
  return (
    <form onSubmit={(event) => { event.preventDefault(); throw new Error("A preset must not submit"); }}>
      <PromptEditModelSelector
        value={mode}
        onChange={(value) => {
          setMode(value);
          if (!isTuziPromptEditMode(value)) setPreset(null);
        }}
        preset={preset}
        onPresetChange={(value) => {
          setPreset(value);
          if (value) setInstruction("");
        }}
      />
      <textarea aria-label="测试指令" value={instruction} onChange={(event) => {
        setInstruction(event.target.value);
        setPreset(null);
      }} />
    </form>
  );
}

it("keeps legacy 2K/4K and selects the new 2K provider separately", () => {
  render(<Wrapper />);
  expect(screen.getByRole("button", {name:"模型1"})).toHaveAttribute("aria-pressed","true");
  expect(screen.getByRole("button", {name:"4K"})).toHaveAttribute("aria-pressed","true");
  fireEvent.click(screen.getByRole("button", {name:"模型pro"}));
  expect(screen.queryByRole("button", {name:"4K"})).not.toBeInTheDocument();
  expect(screen.getByText(/当前实测输出2K/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", {name:"模型1"}));
  expect(screen.getByRole("button", {name:"4K"})).toHaveAttribute("aria-pressed","true");
  fireEvent.click(screen.getByRole("button", {name:"2K"}));
  expect(screen.getByRole("button", {name:"2K"})).toHaveAttribute("aria-pressed","true");
});

it("uses ordinary prompt-edit pricing for Seedream and keeps old 4K pricing", () => {
  expect(toPromptEditModel("seedream_pro")).toBe("seedream_pro");
  expect(toPromptEditModel("standard")).toBe("new");
  expect(toPromptEditModel("pro_4k")).toBe("pro_4k");
  expect(resolvePricingServiceKey("prompt_edit",{promptEditMode:"seedream_pro"})).toBe("prompt_edit");
  expect(resolvePricingServiceKey("prompt_edit",{promptEditMode:"pro_4k"})).toBe("prompt_edit_pro_4k");
});

it("highlights presets without filling the input, and manual input clears selection", () => {
  render(<Wrapper />);
  expect(screen.queryByRole("button", { name: "接循环" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "兔子模型" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "多功能模型" }));
  expect(screen.getByRole("button", { name: "2K" })).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(screen.getByRole("button", { name: "8K" }));
  expect(screen.getByRole("button", { name: "8K" })).toHaveAttribute("aria-pressed", "true");
  const instruction = screen.getByRole("textbox", { name: "测试指令" });
  const fill = screen.getByRole("button", { name: "接循环" });
  const transparent = screen.getByRole("button", { name: "去除底色" });
  fireEvent.click(fill);
  expect(fill).toHaveAttribute("aria-pressed", "true");
  expect(instruction).toHaveValue("");
  fireEvent.click(transparent);
  expect(fill).toHaveAttribute("aria-pressed", "false");
  expect(transparent).toHaveAttribute("aria-pressed", "true");
  expect(instruction).toHaveValue("");
  fireEvent.change(instruction, { target: { value: "手写提示词" } });
  expect(transparent).toHaveAttribute("aria-pressed", "false");
  expect(instruction).toHaveValue("手写提示词");
  fireEvent.click(transparent);
  expect(instruction).toHaveValue("");
  fireEvent.click(transparent);
  expect(transparent).toHaveAttribute("aria-pressed", "false");
  fireEvent.click(fill);
  fireEvent.click(screen.getByRole("button", { name: "模型1" }));
  expect(screen.queryByRole("button", { name: "8K" })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "4K" })).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(screen.getByRole("button", { name: "多功能模型" }));
  expect(screen.getByRole("button", { name: "8K" })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("button", { name: "接循环" })).toHaveAttribute("aria-pressed", "false");
});

it("keeps the 2K price key and requests independent 4K and 8K quotes", () => {
  expect(resolvePricingServiceKey("prompt_edit", { promptEditMode: "tuzi_banana_2k" })).toBe("prompt_edit");
  expect(resolvePricingServiceKey("prompt_edit", { promptEditMode: "tuzi_banana_4k" })).toBe("prompt_edit_tuzi_banana_4k");
  expect(resolvePricingServiceKey("prompt_edit", { promptEditMode: "tuzi_banana_8k" })).toBe("prompt_edit_tuzi_banana_8k");
  expect(resolvePricingServiceKey("upscale", { upscaleEngine: "tuzi_8k" })).toBe("upscale_tuzi_8k");
});
