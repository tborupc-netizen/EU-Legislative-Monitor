import { createVerifiedEmailHandler } from "./handler.mjs";

Deno.serve(createVerifiedEmailHandler({ env: (name: string) => Deno.env.get(name) }));
