import os
import time
from concurrent.futures import ThreadPoolExecutor

from dotenv import load_dotenv
from pathlib import Path
from openai import OpenAI, APIConnectionError, APIStatusError

from agent.prompts import EXTRACT

load_dotenv(Path(__file__).resolve().parents[1]/".env")


def configured():
    return bool(os.getenv("OPENAI_API_KEY") and os.getenv("OPENAI_MODEL"))


class Client:
    mode = "agent"

    def __init__(self):
        if not configured():
            raise ValueError("请配置 OPENAI_API_KEY 和 OPENAI_MODEL")
        self.model = os.environ["OPENAI_MODEL"]
        self.sdk = OpenAI(max_retries=0, base_url=os.getenv("OPENAI_BASE_URL") or None)

    def request(self, messages, tools, deadline):
        options = dict(tools=tools, tool_choice="auto") if tools else {}
        # DeepSeek thinking mode requires additional reasoning fields on tool turns.
        base = getattr(self.sdk, "base_url", None)
        if getattr(base, "host", None) == "api.deepseek.com":
            options["extra_body"] = {"thinking": {"type": "disabled"}}
        for attempt in range(2):
            seconds = min(30., deadline - time.monotonic())
            if seconds <= 0:
                raise TimeoutError
            # SDK socket timeouts alone do not bound the full request duration.
            pool = ThreadPoolExecutor(max_workers=1)
            try:
                job = pool.submit(self.sdk.chat.completions.create, model=self.model,
                                  messages=messages, timeout=seconds, **options)
                return job.result(timeout=seconds)
            except (APIConnectionError, APIStatusError, TimeoutError) as exc:
                if isinstance(exc, APIStatusError) and exc.status_code not in (408,429) and exc.status_code < 500:
                    raise
                if attempt:
                    raise TimeoutError from exc
            finally:
                pool.shutdown(wait=False, cancel_futures=True)

    def extract(self, text):
        prompt = EXTRACT
        if self.mode=="optimized" or getattr(self,"use_v3",False):
            prompt += "只输出裸JSON对象。区域代码去掉区、区域后缀，例如X区写X。不要补充未提到的字段。"
        answer = self.request([dict(role="system", content=prompt),
                               dict(role="user", content=text)], [], time.monotonic()+60)
        return answer.choices[0].message.content

