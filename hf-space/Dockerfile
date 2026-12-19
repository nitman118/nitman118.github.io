# Hugging Face Docker Spaces run this image and send traffic to port 7860.
FROM python:3.11-slim

# Spaces run the container as user 1000, so create that user and work as it.
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    HF_HOME=/home/user/.cache/huggingface
WORKDIR /home/user/app

COPY --chown=user requirements.txt .
RUN pip install --no-cache-dir --upgrade -r requirements.txt

# Download the model while the image is built, so a cold start
# does not also have to download about 1.6 GB of weights.
ARG MODEL_ID=facebook/bart-large-mnli
ENV MODEL_ID=${MODEL_ID}
RUN python -c "import os; from transformers import pipeline; pipeline('zero-shot-classification', model=os.environ['MODEL_ID'])"

COPY --chown=user app.py .

EXPOSE 7860
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "7860"]
