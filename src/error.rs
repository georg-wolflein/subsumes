use std::borrow::Cow;
use std::fmt;

use crate::Side;

/// The input cannot be checked at all.
///
/// This is not [`Verdict::Unknown`](crate::Verdict::Unknown), which is the answer for two valid
/// schemas that the library cannot decide.
///
/// A location is a URI reference whose fragment is a JSON Pointer, such as
/// `#/properties/age/minimum`. Inside a meta-schema of the draft it starts with the URI of that
/// meta-schema.
#[derive(Debug, Clone, PartialEq, Eq)]
#[non_exhaustive]
pub enum Error {
    /// The value is neither an object nor a boolean, so it is not a schema.
    NotASchema {
        /// Which of the two arguments it is.
        schema: Side,
    },
    /// A schema declares a dialect other than draft 2020-12.
    UnsupportedDialect {
        /// The argument whose check ran into it.
        schema: Side,
        /// Where the `$schema` is.
        location: String,
        /// The value of the `$schema`.
        dialect: String,
    },
    /// A keyword has a value that the draft does not allow, such as `"minLength": "3"`, two
    /// parts of a schema declare the same `$id` or the same anchor, or a reference points
    /// below an `$id` in a place where the draft puts no schema.
    ///
    /// This is an error wherever the keyword stands, even in a definition that nothing uses.
    InvalidKeyword {
        /// The argument whose check ran into it.
        schema: Side,
        /// Where the keyword is.
        location: String,
        /// What the value must be.
        message: String,
    },
    /// A reference resolves to nothing: the schema has no resource with that URI, or the
    /// fragment names nothing in the resource. A schema has to carry what it references, apart
    /// from the meta-schemas of the draft.
    UnresolvedReference {
        /// The argument whose check ran into it.
        schema: Side,
        /// Where the `$ref` or `$dynamicRef` is.
        location: String,
        /// The reference as written.
        reference: String,
    },
}

impl Error {
    /// The argument at fault, the location within it and what went wrong there.
    ///
    /// The detail follows the location in a sentence. When the value as a whole is no
    /// schema, the location is absent and the detail follows the name of the schema.
    pub fn parts(&self) -> (Side, Option<&str>, Cow<'_, str>) {
        match self {
            Self::NotASchema { schema } => {
                (*schema, None, "is neither an object nor a boolean".into())
            }
            Self::UnsupportedDialect {
                schema,
                location,
                dialect,
            } => (
                *schema,
                Some(location),
                format!("declares the dialect {dialect}, and only draft 2020-12 is supported")
                    .into(),
            ),
            Self::InvalidKeyword {
                schema,
                location,
                message,
            } => (*schema, Some(location), Cow::Borrowed(message)),
            Self::UnresolvedReference {
                schema,
                location,
                reference,
            } => (
                *schema,
                Some(location),
                format!("refers to {reference}, which resolves to nothing").into(),
            ),
        }
    }
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let (schema, location, detail) = self.parts();
        if let Some(location) = location {
            write!(f, "{location} in ")?;
        }
        write!(f, "schema {schema} {detail}")
    }
}

impl std::error::Error for Error {}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_detail_does_not_include_the_side_or_location() {
        let error = Error::UnresolvedReference {
            schema: Side::A,
            location: "#/items/$ref".into(),
            reference: "#/schema B".into(),
        };
        let (side, location, detail) = error.parts();
        assert_eq!(side, Side::A);
        assert_eq!(location, Some("#/items/$ref"));
        assert_eq!(detail, "refers to #/schema B, which resolves to nothing");
        assert_eq!(
            error.to_string(),
            format!("#/items/$ref in schema A {detail}")
        );
    }
}
