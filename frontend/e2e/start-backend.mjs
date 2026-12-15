// Starts an isolated FINORA API for end-to-end tests: a throwaway MongoDB database
// (migrations run on startup), random test secrets, no scheduler or network FX.
// Needs a MongoDB replica set; override with FINORA_E2E_MONGODB_URI.
import { spawn, spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const backend = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "backend");
const py = [join(backend, ".venv", "Scripts", "python.exe"), join(backend, ".venv", "bin", "python")].find(existsSync) ?? "python";
const uri = process.env.FINORA_E2E_MONGODB_URI ?? "mongodb://127.0.0.1:27018/?replicaSet=rs0&directConnection=true";
const dbName = `finora_e2e_${randomBytes(5).toString("hex")}`;

// Fernet key = 32 random bytes, urlsafe base64.
const fernet = randomBytes(32).toString("base64").replace(/\+/g, "-").replace(/\//g, "_");
const env = {
  ...process.env,
  FINORA_ENVIRONMENT: "test",
  FINORA_MONGODB_URI: uri,
  FINORA_MONGODB_DB: dbName,
  FINORA_ENCRYPTION_KEYS: fernet,
  FINORA_SESSION_SECRET: randomBytes(48).toString("hex"),
  FINORA_REGISTER_RATE_LIMIT: "200/60",
  FINORA_LOGIN_RATE_LIMIT: "200/60",
  FINORA_REDIS_URL: "",
  FINORA_SCHEDULER_ENABLED: "false",
  FINORA_FX_PROVIDER_URL: "",
  FINORA_COOKIE_SECURE: "false",
};

// On Windows the test runner can kill this process before its exit handlers run, leaving the
// previous run's database behind. Sweep leftover e2e databases first (only names this script makes;
// don't run two e2e suites against the same MongoDB at once).
spawnSync(py, ["-c", [
  "import sys; from pymongo import MongoClient",
  "c = MongoClient(sys.argv[1], serverSelectionTimeoutMS=3000)",
  "[c.drop_database(n) for n in c.list_database_names() if n.startswith('finora_e2e_')]",
].join("\n"), uri], { cwd: backend, stdio: "ignore" });

const server = spawn(py, ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8001"], { cwd: backend, env, stdio: "inherit" });
let cleaned = false;
const cleanup = () => {
  if (cleaned) return;
  cleaned = true;
  server.kill();
  spawnSync(py, ["-c", "import sys; from pymongo import MongoClient; MongoClient(sys.argv[1], serverSelectionTimeoutMS=3000).drop_database(sys.argv[2])", uri, dbName],
    { cwd: backend, stdio: "ignore" });
};
process.on("SIGINT", () => { cleanup(); process.exit(0); });
process.on("SIGTERM", () => { cleanup(); process.exit(0); });
process.on("exit", cleanup);
server.on("exit", (code) => { cleanup(); process.exit(code ?? 0); });
