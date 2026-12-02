import boto3
import os
import json
from dotenv import load_dotenv

load_dotenv(override=True)


client = boto3.client(
    "bedrock-runtime",
    region_name=os.getenv("AWS_REGION"),
    aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
    aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
)

# Test1: Amazon Titan embeddings
embeddings_response = client.invoke_model(
    modelId=os.getenv("BEDROCK_EMBED_MODEL"),
    body=json.dumps(
        {
            "inputText": "Hello, world! This is a test of the Amazon Titan embeddings model.",
            "dimensions": 1024,
            "normalize": True
        }
    ),
    contentType="application/json",
    accept="application/json"
)

embeddings_result = json.loads(
    embeddings_response["body"].read().decode("utf-8"))

print("Embeddings response:", embeddings_result)
print("Embeddings response type:", type(embeddings_result))
print("Embedding Dimensions:", len(embeddings_result.get("embedding", [])))

#Test2: AWS Nova lite
chat_response = client.converse(
    modelId=os.getenv("BEDROCK_CHAT_MODEL"),
    messages=[
        {
            "role": "user",
            "content": [{"text": "Explain RAG in simple terms."}]
        }
    ],
    inferenceConfig={"maxTokens": 200}
)

print("Chat response:", chat_response["output"]["message"]["content"][0]["text"])