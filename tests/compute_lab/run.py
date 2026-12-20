"""Rebuild the disposable Sub2API protocol lab. No cloud accounts or production data.

Run at repository root using python -B tests/compute_lab/run.py after pulling
the four pinned images. Docker Compose must support !reset. Set
EDONE_COURSE_TEST_DIR for real YSCOT coverage. Add --browser after web build.
"""
from pathlib import Path
import argparse
import json
import os
import secrets
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path[:0]=[str(ROOT),str(HERE.parent)]
from compute_lab import MODELS
from deployment.compute_config import main as config


def synthetic_channels():
    keys={name:"sk-"+secrets.token_hex(28) for name in MODELS}
    sql=["BEGIN;", """INSERT INTO users (email,username,password_hash,balance,concurrency,restrict_public_groups)
                    VALUES ('synthetic@example.invalid','Synthetic user','no-login',1000,24,true);"""]
    for name,(platform,model,_) in MODELS.items():
        base="http://mock:8096"
        if platform not in ("anthropic","gemini"):base+="/v1"
        auth={"base_url":base,"api_key":"fixture-"+name+"-only",
              "model_mapping":{model:model}}
        if platform in ("zhipu","deepseek","minimax","kimi"):
            auth.update(account_mode="payg",api_protocol="chat_completions")
        extra={"openai_responses_mode":"force_chat_completions"} if platform=="openai" else {}
        # Names, routes and lower-privilege test users are all local constants.
        # No administrator settings are read or changed.
        sql.append(f"""
          INSERT INTO groups(name,platform,rate_multiplier,is_exclusive,allow_messages_dispatch)
            VALUES ('lab-{name}','{platform}',1,true,true);
          INSERT INTO accounts(name,platform,type,credentials,extra,concurrency)
            VALUES ('lab-{name}','{platform}','apikey','{json.dumps(auth)}','{json.dumps(extra)}',12);
          INSERT INTO account_groups (account_id,group_id)
            SELECT a.id,g.id FROM accounts a,groups g WHERE g.name='lab-{name}' AND a.name=g.name;
          INSERT INTO user_allowed_groups (user_id,group_id)
            SELECT u.id,g.id FROM users u,groups g WHERE u.email='synthetic@example.invalid' AND g.name='lab-{name}';
          INSERT INTO api_keys (key,user_id,group_id,name)
            SELECT '{keys[name]}',u.id,g.id,'synthetic route' FROM users u,groups g
            WHERE u.email='synthetic@example.invalid' AND g.name='lab-{name}';
        """)
    sql.append("COMMIT;")
    return keys,"\n".join(sql)


def main():
    opts=argparse.ArgumentParser(description=__doc__)
    opts.add_argument("--browser",action="store_true")
    opts.add_argument("--pull",action="store_true",help="Pull the four pinned images before starting.")
    args=opts.parse_args()
    project="edonelab"+secrets.token_hex(8)
    with tempfile.TemporaryDirectory(prefix="edone-qa-") as scratch:
        root=Path(scratch).resolve()
        env_file=root/"generated.env"
        config(["init","--file",str(env_file),"--admin","test-only@example.invalid","--host","mock.invalid"])
        env={k:v for k,v in os.environ.items() if not k.startswith(("EDONE_","COMPOSE_"))}
        def compose(*cmd,**opts):
            return subprocess.run(["docker","compose","--project-name",project,"--env-file",str(env_file),
                "-f",str(ROOT/"deployment/compute.compose.yml"),"-f",str(HERE/"isolated.yml"),*cmd],
                cwd=ROOT,env=env,check=True,text=True,encoding="utf-8",**opts)
        spec=json.loads(compose("config","--format","json",capture_output=True).stdout)
        for service,details in spec["services"].items():
            if service=="relay":continue
            if details.get("ports") or not all(spec["networks"][n].get("internal") for n in details["networks"]):
                raise RuntimeError("The fixture must have no external network or published services.")
        if args.pull:compose("pull")
        try:
            compose("up","-d","--wait","--wait-timeout","150","--pull","never")
            keys,sql=synthetic_channels()
            try:
                compose("exec","-T","db","psql","-v","ON_ERROR_STOP=1","-U","sub2api","-d","sub2api",
                        input=sql,capture_output=True)
            except subprocess.CalledProcessError as e:
                # Never include SQL text, which can contain a temporary gateway key.
                print(e.stderr.splitlines()[0][:150] if e.stderr else "Could not load synthetic routes.")
                raise
            route=root/"routes.json"
            route.write_text(json.dumps({"origin":"http://127.0.0.1:19328","channels":keys}),encoding="utf8")
            route.chmod(0o600)
            env.update(EDONE_COMPUTE_TEST_CONFIG=str(route),PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",PYTHONUTF8="1")
            for name in ("EDONE_COMPUTE_SHOTS","EDONE_COURSE_TEST_DIR","EDONE_COMPUTE_BROWSER"):
                if name in os.environ:env[name]=os.environ[name]
            tests=["tests/compute_live.py"]
            if args.browser:tests.append("tests/ui_compute.py::test_ui_loopback")
            code=subprocess.run([sys.executable,"-B","-m","pytest","-q","-s","--tb=short",
                                 "-p","no:cacheprovider","--disable-warnings",*tests],env=env,cwd=ROOT).returncode
            if code:
                compose("logs","mock","--tail=60")
                raise SystemExit(code)
        finally:
            # Only the random project just created here owns these temporary volumes.
            compose("down","--volumes","--timeout","5")


if __name__=="__main__":
    main()
