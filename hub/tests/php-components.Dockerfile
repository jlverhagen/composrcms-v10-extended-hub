ARG PHP_MINOR=8.4
FROM php:${PHP_MINOR}-cli
RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-cryptography python3-jsonschema python3-pil git libpng-dev libjpeg62-turbo-dev \
    && docker-php-ext-configure gd --with-jpeg \
    && docker-php-ext-install gd \
    && rm -rf /var/lib/apt/lists/*
