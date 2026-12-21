<?php
namespace Extended\MemberXlsx;

// Each export holds its directory lock until all streams close.
final class Scratch
{
    private static ?string $dir = null;

    private static function root(): string
    {
        $root = dirname(get_file_base()) . '/extended-addon-private';
        if (realpath($root) !== $root || !is_dir($root)
            || (fileperms($root) & 0777) !== 0700 || fileowner($root) !== fileowner('/proc/self')) {
            throw new \RuntimeException('Private scratch unavailable');
        }
        return $root;
    }

    private static function lock(string $path)
    {
        $handle = fopen($path, 'r');
        if (!$handle || !flock($handle, LOCK_EX | LOCK_NB)) {
            if ($handle) {
                fclose($handle);
            }
            return null;
        }
        return $handle;
    }

    public static function stream()
    {
        $handle = fopen(self::path(), 'x+b');
        if (!$handle) {
            throw new \RuntimeException('Spool unavailable');
        }
        return $handle;
    }

    public static function path(): string
    {
        if (self::$dir === null) {
            throw new \LogicException('Missing export scope');
        }
        return self::$dir . '/' . bin2hex(random_bytes(16));
    }

    public static function during(callable $callback)
    {
        if (self::$dir !== null) {
            throw new \LogicException('Nested export');
        }
        $root = self::root();
        $gate = fopen($root, 'r');
        if (!$gate || !flock($gate, LOCK_EX)) {
            throw new \RuntimeException('Scratch lock unavailable');
        }
        try {
            $dir = $root . '/job-' . bin2hex(random_bytes(16));
            if (!mkdir($dir, 0700) || !($lock = self::lock($dir))) {
                throw new \RuntimeException('Cannot reserve export');
            }
        } finally {
            fclose($gate);
        }
        self::$dir = $dir;
        try {
            return $callback();
        } finally {
            self::$dir = null;
            try {
                $cleanup = fopen($root, 'r');
                if ($cleanup && flock($cleanup, LOCK_EX)) {
                    self::remove($dir);
                    fclose($cleanup);
                }
            } finally {
                fclose($lock);
            }
        }
    }

    private static function remove(string $dir): bool
    {
        $files = [];
        foreach (new \FilesystemIterator($dir) as $item) {
            // libzip also creates an adjacent temporary archive during close.
            if (!preg_match('/^[a-f0-9]{32}(?:\.[A-Za-z0-9]{6})?$/D', $item->getFilename())
                || $item->isLink() || !$item->isFile() || $item->getOwner() !== fileowner('/proc/self')
                || lstat($item->getPathname())['nlink'] !== 1) {
                return false;
            }
            $files[] = $item->getPathname();
        }
        foreach ($files as $file) {
            if (!unlink($file)) {
                return false;
            }
        }
        return rmdir($dir);
    }

    public static function recover(): int
    {
        $root = self::root();
        $gate = self::lock($root);
        if (!$gate) {
            return 0;
        }
        $count = 0;
        try {
            foreach (new \FilesystemIterator($root) as $job) {
                if (!preg_match('/^job-[a-f0-9]{32}$/D', $job->getFilename())
                    || $job->isLink() || !$job->isDir() || $job->getOwner() !== fileowner('/proc/self')
                    || ($job->getPerms() & 0777) !== 0700) {
                    continue;
                }
                $dir = $job->getPathname();
                $lock = self::lock($dir);
                if ($lock) {
                    try {
                        if (self::remove($dir) && ++$count >= 32) {
                            break;
                        }
                    } finally {
                        fclose($lock);
                    }
                }
            }
        } finally {
            fclose($gate);
        }
        return $count;
    }
}
