# Lambda container packaging

The image uses Python 3.15 and the existing `script.lambda_handler`.
Dependencies are declared in `pyproject.toml` and installed during the image build.
Only application modules and the Markdown skills are copied into the image.
The previously bundled dependency directories remain untouched.

With Docker running and logged in to ECR, build and push the Arm64 image for
daily deployment from the project directory.

```sh
docker buildx build \
  --platform linux/arm64 \
  --provenance=false \
  --sbom=false \
  --tag 069089525989.dkr.ecr.us-east-1.amazonaws.com/agentic-ai/doyle:lambda-v2 \
  --push .
```

Select `lambda-v2` in Lambda with the Arm64 architecture. Use a new tag
when you need to identify a specific deployment. Existing ZIP functions require a new function
for the image package type. Supply the application's existing environment
variables in the new function configuration.

Dependency versions currently use ranges. For fully repeatable builds, add a
resolved lockfile once the target architecture and dependency versions have
been validated.

## Conversation history

Set the Lambda environment variable `MAX_MESSAGES` to a positive integer to
control how many individual user and assistant messages are retained per chat.
The default is 20. History is also bounded by DynamoDB's item size limit.

Telegram replies include individual copy buttons for factual values identified
by the agent. Telegram supports up to 256 characters per copied value.
