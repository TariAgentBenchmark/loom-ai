import { useState } from "react";
import { render, screen, fireEvent } from "@testing-library/react";
import PromptEditModelSelector from "@/components/PromptEditModelSelector";
import { PromptEditMode, toPromptEditModel, resolvePricingServiceKey } from "@/lib/processing";

function Wrapper() {
  const [mode, setMode] = useState<PromptEditMode>("pro_4k");
  const [instruction, setInstruction] = useState("");
  return (
    <form onSubmit={(event) => { event.preventDefault(); throw new Error("A preset must not submit"); }}>
      <PromptEditModelSelector value={mode} onChange={setMode} onInstructionChange={setInstruction} />
      <textarea aria-label="测试指令" value={instruction} onChange={(event) => setInstruction(event.target.value)} />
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

it("offers 2K/4K/8K and editable presets only for Tuzi", () => {
  render(<Wrapper />);
  expect(screen.queryByRole("button", { name: "接循环" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "兔子模型" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "多功能模型" }));
  expect(screen.getByRole("button", { name: "2K" })).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(screen.getByRole("button", { name: "8K" }));
  expect(screen.getByRole("button", { name: "8K" })).toHaveAttribute("aria-pressed", "true");
  const instruction = screen.getByRole("textbox", { name: "测试指令" });
  fireEvent.click(screen.getByRole("button", { name: "接循环" }));
  expect(instruction).toHaveValue("补齐图中空白纯色处图案，其他不变");
  fireEvent.click(screen.getByRole("button", { name: "去除底色" }));
  expect(instruction).toHaveValue("去除图中底色，生成透明底，其他不变");
  fireEvent.change(instruction, { target: { value: "用户修改后的提示词" } });
  expect(instruction).toHaveValue("用户修改后的提示词");
  fireEvent.click(screen.getByRole("button", { name: "模型1" }));
  expect(screen.queryByRole("button", { name: "8K" })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "4K" })).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(screen.getByRole("button", { name: "多功能模型" }));
  expect(screen.getByRole("button", { name: "8K" })).toHaveAttribute("aria-pressed", "true");
});

it("shares the old 2K and 4K quote keys, but requests a dedicated 8K quote", () => {
  expect(resolvePricingServiceKey("prompt_edit", { promptEditMode: "tuzi_banana_2k" })).toBe("prompt_edit");
  expect(resolvePricingServiceKey("prompt_edit", { promptEditMode: "tuzi_banana_4k" })).toBe("prompt_edit_pro_4k");
  expect(resolvePricingServiceKey("prompt_edit", { promptEditMode: "tuzi_banana_8k" })).toBe("prompt_edit_tuzi_banana_8k");
  expect(resolvePricingServiceKey("upscale", { upscaleEngine: "tuzi_8k" })).toBe("upscale_tuzi_8k");
});
