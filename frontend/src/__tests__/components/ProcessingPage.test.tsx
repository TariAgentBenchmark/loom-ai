import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import ProcessingPage from "@/components/ProcessingPage";
import { getServiceCost } from "@/lib/api";

jest.mock("@/components/HistoryList", () => () => null);
jest.mock("@/lib/api", () => ({
  ...jest.requireActual("@/lib/api"),
  getServiceCost: jest.fn().mockResolvedValue({ unit_cost: 1 }),
  getPublicServicePrices: jest.fn().mockResolvedValue({ data: [{ service_key: "extract_pattern_combined", price_credits: 1.7 }] }),
}));

describe("upscale options", () => {
  const renderPage = (
    upscaleEngine?: "runninghub_vr2" | "runninghub_4k_ultra" | "tuzi_8k",
  ) => {
    const onUpscaleEngineChange = jest.fn();
    render(
      <ProcessingPage
        method="upscale"
        imagePreview={null}
        processedImage={null}
        isProcessing={false}
        hasUploadedImage={false}
        onProcessImage={jest.fn()}
        onDragOver={jest.fn()}
        onDrop={jest.fn()}
        fileInputRef={React.createRef<HTMLInputElement>()}
        onFileInputChange={jest.fn()}
        accessToken="test-token"
        upscaleEngine={upscaleEngine}
        onUpscaleEngineChange={onUpscaleEngineChange}
      />,
    );
    return onUpscaleEngineChange;
  };

  beforeEach(() => jest.clearAllMocks());

  it("removes HD1, renames HD2 to HD and selects it by default", async () => {
    const onChange = renderPage();
    const hdButton = screen.getByRole("button", { name: "高清", exact: true });
    expect(hdButton).toHaveClass("border-blue-500");
    expect(screen.queryByRole("button", { name: /通用[12]|高清[12]/ })).not.toBeInTheDocument();

    fireEvent.click(hdButton);
    expect(onChange).toHaveBeenCalledWith("runninghub_vr2");
    fireEvent.click(screen.getByRole("button", { name: "4K超清" }));
    expect(onChange).toHaveBeenCalledWith("runninghub_4k_ultra");

    await waitFor(() => {
      expect(getServiceCost).toHaveBeenCalledWith(
        "upscale_runninghub_vr2", "test-token", 1,
        expect.objectContaining({ upscaleEngine: "runninghub_vr2" }),
      );
    });
  });

  it("does not duplicate the global header inside the processing pane", async () => {
    renderPage();
    expect(screen.queryByRole("button", { name: "套餐充值" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /返回/ })).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "AI高清", level: 1 })).toHaveClass("sr-only");
    expect(screen.getByRole("button", { name: "联系管理员" })).toBeInTheDocument();
    await waitFor(() => expect(getServiceCost).toHaveBeenCalled());
  });

  it("adds a separate Tuzi 8K option and uses its price", async () => {
    const onChange = renderPage("tuzi_8k");
    const option = screen.getByRole("button", { name: "8K超清" });
    expect(option).toHaveClass("border-blue-500");
    fireEvent.click(option);
    expect(onChange).toHaveBeenCalledWith("tuzi_8k");
    await waitFor(() => {
      expect(getServiceCost).toHaveBeenCalledWith(
        "upscale_tuzi_8k", "test-token", 1, expect.objectContaining({ upscaleEngine: "tuzi_8k" }),
      );
    });
  });

  it("keeps the 4K selection and its price", async () => {
    renderPage("runninghub_4k_ultra");
    expect(screen.getByRole("button", { name: "4K超清" })).toHaveClass("border-blue-500");
    await waitFor(() => {
      expect(getServiceCost).toHaveBeenCalledWith(
        "upscale_runninghub_4k_ultra", "test-token", 1,
        expect.objectContaining({ upscaleEngine: "runninghub_4k_ultra" }),
      );
    });
  });
});

it("shows extraction to visitors but gates upload, generation and batch behind login", async () => {
  const login = jest.fn();
  const processImage = jest.fn();
  const batch = jest.fn();
  const fileInput = React.createRef<HTMLInputElement>();
  render(
    <ProcessingPage
      method="extract_pattern"
      patternType="combined"
      imagePreview={null}
      processedImage={null}
      isProcessing={false}
      hasUploadedImage={false}
      onRequestLogin={login}
      onProcessImage={processImage}
      onBatchModeChange={batch}
      onDragOver={jest.fn()}
      onDrop={jest.fn()}
      fileInputRef={fileInput}
      onFileInputChange={jest.fn()}
    />,
  );
  const upload = screen.getByRole("button", { name: /拖拽图片或点击上传/ });
  const openPicker = jest.spyOn(fileInput.current!, "click");
  fireEvent.click(upload);
  fireEvent.keyDown(upload, { key: "Enter" });
  fireEvent.click(screen.getByRole("button", { name: "登录后生成" }));
  fireEvent.click(screen.getByRole("button", { name: "批量处理" }));
  expect(login).toHaveBeenCalledTimes(4);
  expect(openPicker).not.toHaveBeenCalled();
  expect(processImage).not.toHaveBeenCalled();
  expect(batch).not.toHaveBeenCalled();
  expect(fileInput.current).toBeDisabled();
  await screen.findByText(/1.7 积分\/次/);
});
