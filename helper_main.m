// Keep EventKit in this app's process, with its own macOS privacy identity.
// The caller supplies only a random local session ID. No script argument is accepted.
#include <Python.h>
#import <Foundation/Foundation.h>
#include <sys/stat.h>
#include <unistd.h>

int main(int argc, char *argv[]) {
    @autoreleasepool {
        if (argc != 2 || strlen(argv[1]) != 32 ||
            strspn(argv[1], "0123456789abcdef") != 32) return 64;
        umask(0077);
        NSBundle *app = NSBundle.mainBundle;
        NSString *base = app.bundlePath.stringByDeletingLastPathComponent;
        NSString *python = [base stringByAppendingPathComponent:@".venv/bin/python"];
        NSString *resources = app.resourcePath;
        if (!resources || ![NSFileManager.defaultManager isExecutableFileAtPath:python]) return 65;
        // Use the installed environment but ignore user Python and startup options.
        unsetenv("__PYVENV_LAUNCHER__");
        char *args[] = {(char *)python.fileSystemRepresentation, "-I", "-B", "-c",
            "import sys; sys.path.insert(0, sys.argv[1]); import helper_session; helper_session.run(sys.argv[2])",
            (char *)resources.fileSystemRepresentation, argv[1], NULL};
        return Py_BytesMain(7, args);
    }
}
