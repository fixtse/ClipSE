Use pnpm to manage dependencies.
use pnpm db:generate to generate migration files

Deploying the editor (`services/editor`): commit, `git push origin HEAD:main`, then run `scripts/deploy-editor.sh`. It builds the
image on this machine (devserv), waits until no job is running, and restarts the editor. Don't wait for CI; it still publishes the
image for other machines. Never `docker commit` a container.
