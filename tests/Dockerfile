# Only the disposable unit-test runner needs pytest.
ARG APP_IMAGE=movie-roulette:test
FROM ${APP_IMAGE}
RUN pip install --no-cache-dir pytest==9.2.0 && pip check
