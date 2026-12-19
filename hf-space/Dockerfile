# Hugging Face Docker Spaces run this image and send traffic to port 7860.
FROM python:3.11-slim

# Spaces run the container as user 1000, so create that user and work as it.
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user PATH=/home/user/.local/bin:$PATH
WORKDIR /home/user/app

COPY --chown=user requirements.txt .
RUN pip install --no-cache-dir --upgrade -r requirements.txt

COPY --chown=user app.py agent.py tools.py factory_data.py ./

EXPOSE 7860
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "7860"]
