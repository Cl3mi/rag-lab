ARG POSTGRES_VERSION=17-alpine
FROM postgres:${POSTGRES_VERSION}
ARG PGVECTOR_VERSION=v0.8.0
# Same alpine/musl base as before, so the existing data volume still opens (a Debian image could change
# collation order and silently corrupt text indexes). with_llvm=no skips JIT bitcode; OPTFLAGS="" avoids -march=native.
RUN apk add --no-cache --virtual .build-deps git build-base \
 && git clone --branch "${PGVECTOR_VERSION}" --depth 1 https://github.com/pgvector/pgvector.git /tmp/pgvector \
 && make -C /tmp/pgvector with_llvm=no OPTFLAGS="" \
 && make -C /tmp/pgvector with_llvm=no OPTFLAGS="" install \
 && apk del .build-deps \
 && rm -rf /tmp/pgvector
