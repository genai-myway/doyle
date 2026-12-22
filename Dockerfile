FROM public.ecr.aws/lambda/python:3.15

COPY pyproject.toml /tmp/project/pyproject.toml
RUN python -c "import tomllib; p=tomllib.load(open('/tmp/project/pyproject.toml','rb')); print(chr(10).join(p['project']['dependencies']))" > /tmp/requirements.txt \
    && python -m pip install --no-cache-dir -r /tmp/requirements.txt --target "${LAMBDA_TASK_ROOT}"

COPY agent_service.py agent_skills.py conversation_memory.py email_body.py gmail_workflow.py rag_config.py rag_service.py telegram_service.py tracing.py script.py ${LAMBDA_TASK_ROOT}/
COPY skills/ ${LAMBDA_TASK_ROOT}/skills/

CMD ["script.lambda_handler"]
