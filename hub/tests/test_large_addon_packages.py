"""Large uncompressed addon bounds. Set COMPOSR_TEST_CORE and optionally COMPOSR_TEST_ADDON."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'publisher'))
from build_catalogue import inspect_tar, CatalogueError, MAX_ARCHIVE_BYTES, MAX_EXTRACTED_BYTES

CORE = Path(os.environ.get('COMPOSR_TEST_CORE', Path(__file__).resolve().parents[2] / 'cms'))
PHP = shutil.which('php')
LIMIT = 200 * 1024 * 1024


def sparse_archive(path, size):
    info = b'name=large_fixture\n'
    first = tarfile.TarInfo('addon.inf')
    first.size = len(info)
    payload = tarfile.TarInfo('fixture.bin')
    payload.size = size - 2560
    with path.open('wb') as stream:
        stream.write(first.tobuf(format=tarfile.USTAR_FORMAT))
        stream.write(info + b'\0' * (512 - len(info)))
        stream.write(payload.tobuf(format=tarfile.USTAR_FORMAT))
        stream.seek(payload.size, 1)
        stream.write(b'\0' * 1024)
    assert path.stat().st_size == size


class LargeArchiveTests(unittest.TestCase):
    def test_publisher_boundaries(self):
        self.assertEqual(MAX_ARCHIVE_BYTES, LIMIT)
        self.assertEqual(MAX_EXTRACTED_BYTES, LIMIT)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'large.tar'
            for size in (50 * 1024 * 1024 + 512, LIMIT):
                sparse_archive(path, size)
                self.assertIn('name=large_fixture', inspect_tar(path))
            sparse_archive(path, LIMIT + 512)
            with self.assertRaisesRegex(CatalogueError, 'invalid tar size'):
                inspect_tar(path)

    @unittest.skipUnless(PHP and (CORE / 'sources_custom/extended_addon_download.php').is_file(), 'PHP and reviewed Core checkout required')
    def test_php_preflight_boundaries_with_32m_memory(self):
        code = """
error_reporting(E_ALL);
set_error_handler(function($n,$s,$f,$l){if(error_reporting()&$n)throw new ErrorException($s,0,$n,$f,$l);return false;});
require $argv[1].'/sources_custom/extended_addon_download.php';
try {
 $r=extended_verify_local_addon_package($argv[2],$argv[3],'large_fixture');
 echo json_encode(['status'=>'ACCEPT','bytes'=>$r['bytes'],'peak'=>memory_get_peak_usage(true)]);
} catch(RuntimeException $e) {echo json_encode(['status'=>'REJECT','message'=>$e->getMessage()]);}
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'large.tar'
            for size in (50 * 1024 * 1024 + 512, LIMIT, LIMIT + 512):
                sparse_archive(path, size)
                with path.open('rb') as stream:
                    digest = hashlib.file_digest(stream, 'sha256').hexdigest()
                p = subprocess.run([PHP, '-d', 'memory_limit=32M', '-r', code, str(CORE), str(path), digest], capture_output=True, text=True)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertEqual(p.stderr, '')
                r = json.loads(p.stdout)
                self.assertEqual(r['status'], 'ACCEPT' if size <= LIMIT else 'REJECT')
                if size <= LIMIT:
                    self.assertLess(r['peak'], 32 * 1024 * 1024)
                else:
                    self.assertEqual(r['message'], 'Invalid package size')

    @unittest.skipUnless(PHP and (CORE / 'sources_custom/extended_http_transport.php').is_file(), 'PHP and reviewed Core checkout required')
    def test_transport_byte_budget_with_in_memory_service_adapters(self):
        # Exercise the original write callback without DNS, TLS or provider requests.
        source = (CORE / 'sources_custom/extended_http_transport.php').read_text()
        adapted = source.replace('<?php', '<?php\nnamespace LargeAddonFixture; use \\RuntimeException; use \\Throwable;', 1)
        adapters = r"""
function dns_get_record($host,$flags){return [['ip'=>'8.8.8.8']];}
function curl_init(){return (object)[];}
function curl_setopt_array($curl,$options){
 $GLOBALS['large_options']=$options;
 if($options[CURLOPT_SSL_VERIFYPEER]!==true || $options[CURLOPT_SSL_VERIFYHOST]!==2 || $options[CURLOPT_FOLLOWLOCATION]!==false){throw new \RuntimeException('transport policy changed');}
 return true;
}
function curl_exec($curl){
 $write=$GLOBALS['large_options'][CURLOPT_WRITEFUNCTION];$chunk=str_repeat('x',8192);$left=$GLOBALS['large_bytes'];
 while($left>0){$part=substr($chunk,0,min($left,8192));if($write($curl,$part)!==strlen($part)){return false;}$left-=strlen($part);}
 return true;
}
function curl_getinfo($curl,$info){return $info===CURLINFO_RESPONSE_CODE?200:'8.8.8.8';}
error_reporting(E_ALL);
set_error_handler(function($n,$s,$f,$l){if(error_reporting()&$n)throw new \ErrorException($s,0,$n,$f,$l);return false;});
$checks=0;
foreach([[52428800+8192,209715200,true],[16385,16384,false],[2097153,null,false],[1,209715201,false]] as $case){
 $GLOBALS['large_bytes']=$case[0];$before=glob($argv[1].'/extended-fetch-*');
 try {
  $path=$case[1]===null?extended_transport_fetch('https://example.org/fixture',$argv[1]):extended_transport_fetch('https://example.org/fixture',$argv[1],$case[1]);
  if(!$case[2]||filesize($path)!==$case[0]){throw new \LogicException('wrong acceptance');}
  unlink($path);
 } catch(\RuntimeException $e) {
  if($case[2]){throw $e;}
  if(!in_array($e->getMessage(),['Download exceeds byte limit','Invalid byte limit'],true)){throw $e;}
 }
 if(glob($argv[1].'/extended-fetch-*')!==$before){throw new \LogicException('temporary download leaked');}
 $checks++;
}
echo json_encode(['cases'=>$checks,'peak'=>memory_get_peak_usage(true),'network_calls'=>0]);
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'transport.php'
            path.write_text(adapted + '\n' + adapters)
            p = subprocess.run([PHP, '-d', 'memory_limit=32M', str(path), tmp], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertEqual(p.stderr, '')
            result = json.loads(p.stdout)
            self.assertEqual(result['cases'], 4)
            self.assertLess(result['peak'], 32 * 1024 * 1024)

    @unittest.skipUnless(PHP and os.environ.get('COMPOSR_TEST_ADDON'), 'Actual tutorial TAR path required')
    def test_actual_tutorials_stock_reader_preview_with_32m_memory(self):
        archive = Path(os.environ['COMPOSR_TEST_ADDON'])
        self.assertGreater(archive.stat().st_size, 50 * 1024 * 1024)
        self.assertIn('composr_tutorials', inspect_tar(archive))
        with archive.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        code = """
error_reporting(E_ALL);
set_error_handler(function($n,$s,$f,$l){if(error_reporting()&$n)throw new ErrorException($s,0,$n,$f,$l);return false;});
function mixed(){return null;}
function require_code($name){require_once $GLOBALS['fixture_core'].'/sources/'.$name.'.php';}
$GLOBALS['fixture_core']=$argv[1];
require_once $argv[1].'/sources/files.php';
require_once $argv[1].'/sources_custom/extended_local_addon_handoff.php';
$r=extended_preview_local_addon_handoff($argv[2],'fixture-hub','composr_tutorials',$argv[3]);
echo json_encode(['entries'=>count($r['inventory']),'selectable'=>count($r['selectable_paths']),'peak'=>memory_get_peak_usage(true)]);
"""
        p = subprocess.run([PHP, '-d', 'memory_limit=32M', '-r', code, str(CORE), str(archive), digest], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(p.stderr, '')
        r = json.loads(p.stdout)
        self.assertEqual(r['selectable'], 1454)
        self.assertLess(r['peak'], 32 * 1024 * 1024)


if __name__ == '__main__':
    unittest.main()
