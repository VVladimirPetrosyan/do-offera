FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# RAG node: bake the int8 ONNX embedder into the image (build-time download,
# ~120 MB), so cold starts stay fast and runtime needs no model fetch.
ENV HF_HOME=/app/model-cache
RUN python -c "from huggingface_hub import hf_hub_download; hf_hub_download('xenova/multilingual-e5-small','onnx/model_quantized.onnx'); hf_hub_download('xenova/multilingual-e5-small','tokenizer.json')"
ENV PYTHONUNBUFFERED=1
CMD ["sh", "start.sh"]
