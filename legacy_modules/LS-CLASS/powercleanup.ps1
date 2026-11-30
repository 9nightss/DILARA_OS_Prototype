import os
import sys
import ctypes
import shutil
import subprocess

    def is_admin():
        """Check if the script is running with administrative privileges."""
        try:
            return ctypes.windll.shell32.IsUserAnAdmin()
        except Exception:
            return False

    def run_as_admin():
        """Relaunch the script with elevated privileges if not already admin."""
        if not is_admin():
            print("Requesting Administrative Privileges...")
            # Relaunch the script using ShellExecuteW with 'runas'
            ctypes.windll.shell32.ShellExecuteW(
                None, "runas", sys.executable, f'"{__file__}"', None, 1
            )
            sys.exit(0)

    def safe_clear_directory(directory_path):
        """Safely delete contents of a target directory while skipping locked files."""
        if not os.path.exists(directory_path):
            return
        
        print(f"Cleaning directory: {directory_path}")
        for item in os.listdir(directory_path):
            item_path = os.path.join(directory_path, item)
            try:
                if os.path.isfile(item_path) or os.path.islink(item_path):
                    os.unlink(item_path)
                elif os.path.isdir(item_path):
                    shutil.rmtree(item_path)
            except Exception:
                # Skip files currently locked by active system processes
                pass

    def clean_temp_files():
        """Clear User and Windows Temp directories safely."""
        user_temp = os.environ.get("TEMP")
        system_temp = os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "Temp")
        
        if user_temp:
            safe_clear_directory(user_temp)
        if system_temp:
            safe_clear_directory(system_temp)

    def flush_dns():
        """Flush the local DNS Resolver Cache."""
        print("Flushing DNS Cache...")
        subprocess.run(["ipconfig", "/flushdns"], capture_output=True, text=True)

    def empty_recycle_bin():
        """Empty the Windows Recycle Bin using native API."""
        print("Emptying Recycle Bin...")
        try:
            # Flags: SHERB_NOCONFIRMATION (0x1) | SHERB_NOPROGRESSUI (0x2) | SHERB_NOSOUND (0x4)
            ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 7)
        except Exception as e:
            print(f"Failed to empty Recycle Bin: {e}")

    def run_disk_cleanup():
        """Launch official built-in Windows Disk Cleanup utility."""
        print("Launching Windows Disk Cleanup...")
        subprocess.run(["cleanmgr.exe", "/autoclean"], capture_output=True)

    def main():
        run_as_admin()
        print("--- Safe Windows System Cleaner ---")
        
        clean_temp_files()
        flush_dns()
        empty_recycle_bin()
        run_disk_cleanup()
        
        print("\nCleanup Completed Successfully.")
        input("Press Enter to exit...")

    if __name__ == "__main__":
        main()
# SIG # Begin signature block
# MIIFlAYJKoZIhvcNAQcCoIIFhTCCBYECAQExDzANBglghkgBZQMEAgEFADB5Bgor
# BgEEAYI3AgEEoGswaTA0BgorBgEEAYI3AgEeMCYCAwEAAAQQH8w7YFlLCE63JNLG
# KX7zUQIBAAIBAAIBAAIBAAIBADAxMA0GCWCGSAFlAwQCAQUABCDZj105/UfGQGmQ
# 3kxqZOe8AJfVyhd4AGLRGvgY+euEyaCCAw4wggMKMIIB8qADAgECAhBv+pXOOWqJ
# tE3LNcZePvoBMA0GCSqGSIb3DQEBCwUAMBYxFDASBgNVBAMMC0RpbGFyYU9TRGV2
# MB4XDTI2MTEyMzEzMDE1NVoXDTI3MTEyMzEzMjE1NVowFjEUMBIGA1UEAwwLRGls
# YXJhT1NEZXYwggEiMA0GCSqGSIb3DQEBAQUAA4IBDwAwggEKAoIBAQC9wP5LmHY1
# nZUYUlAclRqNfWCM9vN21oBzMfpBzK7m1rk1Hu5Q7uKKRUmaBN8OozIY3u8VWKfi
# RZO3zSV68Rs6k8mj1exHokKO19OjodyUfUYJNDuGQzOtQS78DRp3qaforjw44RHO
# mhqONqMHP+WYPp1fy56yyLElmg4dBxKEI6zwtzbP7aEQh1K2fAwT2q8aqAS2iN6c
# GEq73+KiklwkQrrniVb23RIrCInc/+CaoV6brdIKNacyoQ8rZMazB8NJDR83I6Pk
# yItRsfuiAVrx1ZVuV6G+NpodQe4Sh7CTxNPk/l2JRxaFUjZMi8dCAcGGlPgookEQ
# ZhGsjusCCMRVAgMBAAGjVDBSMA4GA1UdDwEB/wQEAwIHgDATBgNVHSUEDDAKBggr
# BgEFBQcDAzAMBgNVHRMBAf8EAjAAMB0GA1UdDgQWBBRTjGrQl9KmGQ1qzJt3qBV9
# /LZvrzANBgkqhkiG9w0BAQsFAAOCAQEACcqR9lxZA0tL9DwnEfD5eSljv5BYBm20
# DZ6Ap+G6dOITp6eInTDO/wEgD0hvKby7oP8bHydJZuxgvmajf9HfdEme36WEYN1u
# CjP3Ix2oROOOAYGxP0z3zwofrABGcLDe3w8QyDtRbL0qruGNEtVJFrHFaG0XCb4R
# m5JQvSo+/akEEVtO81C0UWGb3q529SuRRMqxi6r/z+azGnxdFy1DxKR6LYaiePCO
# UTL0c4H8K8sfD+77e4raOIQ06TRvjzfCXfbM2tYEI9Eu2BPI8ZGuFybDZCmZ1f0L
# WsKlxI62sTPraepiOq3W2AbTBPxzPH+UUhlkyMJlafHPBPZrtlEUFDGCAdwwggHY
# AgEBMCowFjEUMBIGA1UEAwwLRGlsYXJhT1NEZXYCEG/6lc45aom0Tcs1xl4++gEw
# DQYJYIZIAWUDBAIBBQCggYQwGAYKKwYBBAGCNwIBDDEKMAigAoAAoQKAADAZBgkq
# hkiG9w0BCQMxDAYKKwYBBAGCNwIBBDAcBgorBgEEAYI3AgELMQ4wDAYKKwYBBAGC
# NwIBFTAvBgkqhkiG9w0BCQQxIgQgv0lSQHFwGRhvNtH4XNt6DwZ9xWjZqV59EfRn
# fTqgLKcwDQYJKoZIhvcNAQEBBQAEggEADzQ7SNZcFy7NovMIrgJHm+n6r4RcGx/K
# xuLkQg28Fbeeq0bCD81Cn6t0DhlSgWG3ZhTPUz/6QeLy0fpFSZGBGHvyOP1EtCl4
# alxRMfeUAFKIgZCAmimV397D75T3Dg5FmZwfwbSfx7DIXpOszM3VM027PMkA5gpu
# 1Jyrfdzzn2HUTDKcf+8z3kzSDcrJpYU91pqX3gFjqC5TTzMd8WiQO5RavQqa39IQ
# zWSNASY703J4KVin2hU4TpbrQODZJrG1dnPjWRpgy/Tin6ITUVSJ7R+/iN3lDgjC
# o3PL6aOL0+UiFKd7z5KDJR76cXwgAyfN0txGtXuA1k91EQ6B0nNvrg==
# SIG # End signature block
