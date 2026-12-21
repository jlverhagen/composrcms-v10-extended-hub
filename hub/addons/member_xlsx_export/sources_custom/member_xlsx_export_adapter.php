<?php
namespace Extended\MemberXlsx;

/**
 * Private adapter for a completed, trusted UTF-8 Core member CSV export.
 * Never parse an uploaded file here. Preserve the CSV order, headings and values.
 * The source and destination must be separate streams owned by the caller.
 */
final class MemberExport
{
    public static function convert($csv, $output): void
    {
        if (!is_resource($csv) || !is_resource($output) || $csv === $output || ftell($csv) !== 0) {
            throw new \InvalidArgumentException('Expected distinct streams and fresh CSV input');
        }
        Workbook::write(self::records($csv), $output);
    }

    /**
     * Build a complete response before any headers or bytes are sent.
     * Call only after authorizing the underlying export. Caller closes the stream.
     * @return array{0: resource, 1: array<string, string>}
     */
    public static function prepareDownload($csv): array
    {
        $out = Scratch::stream();
        if ($out === false) {
            throw new \RuntimeException('Download spool unavailable');
        }
        try {
            self::convert($csv, $out);
            $size = ftell($out);
            if (!$size || !fflush($out) || fstat($out)['size'] !== $size || !rewind($out)) {
                throw new \RuntimeException('Incomplete download spool');
            }
            return [$out, [
                'Content-Type' => 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                'Content-Disposition' => 'attachment; filename="members-' . date('Y-m-d') . '.xlsx"',
                'Content-Length' => (string)$size,
                'Cache-Control' => 'private, no-store',
                'X-Content-Type-Options' => 'nosniff',
            ]];
        } catch (\Throwable $e) {
            fclose($out);
            throw $e;
        }
    }

    private static function records($csv): \Generator
    {
        $width = null;
        while (($row = fgetcsv($csv, separator: ',', enclosure: '"', escape: '')) !== false) {
            if ($width === null) {
                $width = count($row);
                if ($row === [null]) {
                    throw new \RuntimeException('Empty headings');
                }
            }
            if (count($row) !== $width) {
                throw new \RuntimeException('Member CSV row width mismatch');
            }
            yield $row;
        }
        if (!feof($csv) || $width === null) {
            throw new \RuntimeException('Incomplete member CSV');
        }
    }
}
